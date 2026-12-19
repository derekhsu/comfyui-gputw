import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).parents[1] / "scripts" / "comfy_models.py"
SPEC = importlib.util.spec_from_file_location("comfy_models", SCRIPT)
comfy_models = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = comfy_models
SPEC.loader.exec_module(comfy_models)


class ValidationTests(unittest.TestCase):
    def hf_preset(self, filename="nested/flux.safetensors"):
        return {
            "version": 1,
            "name": "example",
            "models": [
                {
                    "name": "flux",
                    "type": "diffusion_model",
                    "source": {
                        "provider": "huggingface",
                        "repo_id": "org/repo",
                        "filename": filename,
                    },
                }
            ],
        }

    def test_hugging_face_model_maps_to_diffusion_models(self):
        model = comfy_models.validate_preset(self.hf_preset())[0]
        self.assertEqual(model.destination_directory, "diffusion_models")
        self.assertEqual(model.destination_filename, "flux.safetensors")

    def test_rejects_path_traversal_before_any_download(self):
        with self.assertRaisesRegex(comfy_models.PresetError, "path traversal"):
            comfy_models.validate_preset(self.hf_preset("../secret.safetensors"))

    def test_rejects_model_name_with_path_traversal(self):
        preset = self.hf_preset()
        preset["models"][0]["name"] = "../outside-models-dir"
        with self.assertRaisesRegex(comfy_models.PresetError, "model name"):
            comfy_models.validate_preset(preset)

    def test_hugging_face_plan_uses_a_staging_directory(self):
        model = comfy_models.validate_preset(self.hf_preset())[0]
        with tempfile.TemporaryDirectory() as temporary:
            models_dir = Path(temporary) / "models"
            staging_dir = models_dir / ".comfy-models-staging" / "flux"
            plan = comfy_models.plan_download(model, models_dir, staging_dir)
            self.assertEqual(
                plan.command,
                [
                    "hf",
                    "download",
                    "org/repo",
                    "nested/flux.safetensors",
                    "--local-dir",
                    str(staging_dir),
                ],
            )
            self.assertEqual(
                plan.destination,
                models_dir / "diffusion_models" / "flux.safetensors",
            )

    def test_civitai_plan_uses_comfyui_layout(self):
        preset = {
            "version": 1,
            "name": "civitai-example",
            "models": [
                {
                    "name": "style",
                    "type": "lora",
                    "source": {"provider": "civitai", "model_version_id": 123456},
                }
            ],
        }
        model = comfy_models.validate_preset(preset)[0]
        plan = comfy_models.plan_download(model, Path("/opt/comfyui/models"), None)
        self.assertEqual(
            plan.command,
            [
                "civitai",
                "download",
                "123456",
                "--layout",
                "comfyui",
                "--root",
                "/opt/comfyui",
            ],
        )


class InstallTests(unittest.TestCase):
    def preset(self):
        return {
            "version": 1,
            "name": "install-example",
            "models": [
                {
                    "name": "flux",
                    "type": "diffusion_model",
                    "source": {
                        "provider": "huggingface",
                        "repo_id": "org/repo",
                        "filename": "nested/flux.safetensors",
                    },
                }
            ],
        }

    def test_dry_run_prints_a_command_without_running_it(self):
        calls = []
        with tempfile.TemporaryDirectory() as temporary:
            output = io.StringIO()
            with redirect_stdout(output):
                comfy_models.install_models(
                    self.preset(),
                    Path(temporary) / "models",
                    dry_run=True,
                    force=False,
                    runner=calls.append,
                )
        self.assertEqual(calls, [])
        self.assertIn("hf download org/repo nested/flux.safetensors", output.getvalue())

    def test_existing_hugging_face_file_is_skipped_without_force(self):
        calls = []
        with tempfile.TemporaryDirectory() as temporary:
            models_dir = Path(temporary) / "models"
            destination = models_dir / "diffusion_models" / "flux.safetensors"
            destination.parent.mkdir(parents=True)
            destination.touch()
            comfy_models.install_models(
                self.preset(),
                models_dir,
                dry_run=False,
                force=False,
                runner=calls.append,
            )
        self.assertEqual(calls, [])

    def test_hugging_face_download_moves_staged_file_to_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            models_dir = Path(temporary) / "models"

            def runner(command):
                staged_file = Path(command[-1]) / "nested" / "flux.safetensors"
                staged_file.parent.mkdir(parents=True)
                staged_file.write_text("model")

            comfy_models.install_models(
                self.preset(),
                models_dir,
                dry_run=False,
                force=False,
                runner=runner,
            )
            self.assertEqual(
                (models_dir / "diffusion_models" / "flux.safetensors").read_text(),
                "model",
            )
            self.assertFalse((models_dir / ".comfy-models-staging").exists())


class UrlProviderTests(unittest.TestCase):
    SHA = "ab" * 32

    def preset(self, url="https://example.com/f.pt", sha256=None, type_="ultralytics_bbox"):
        source = {"provider": "url", "url": url}
        if sha256:
            source["sha256"] = sha256
        return {
            "version": 1,
            "name": "url-example",
            "models": [{"name": "face.pt", "type": type_, "source": source}],
        }

    def test_url_maps_type_directory(self):
        model = comfy_models.validate_preset(self.preset())[0]
        self.assertEqual(model.destination_directory, "ultralytics/bbox")

    def test_url_requires_https(self):
        with self.assertRaises(comfy_models.PresetError):
            comfy_models.validate_preset(self.preset(url="http://example.com/f.pt"))

    def test_url_rejects_bad_sha256(self):
        with self.assertRaises(comfy_models.PresetError):
            comfy_models.validate_preset(self.preset(sha256="zz"))

    def test_url_download_moves_staged_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            models_dir = Path(temporary) / "models"

            def runner(command):
                self.assertEqual(command[0], "curl")
                Path(command[command.index("-o") + 1]).write_text("model")

            comfy_models.install_models(
                self.preset(), models_dir, dry_run=False, force=False, runner=runner
            )
            dest = models_dir / "ultralytics" / "bbox" / "face.pt"
            self.assertEqual(dest.read_text(), "model")

    def test_url_sha256_mismatch_leaves_no_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            models_dir = Path(temporary) / "models"

            def runner(command):
                Path(command[command.index("-o") + 1]).write_text("model")

            with self.assertRaises(comfy_models.PresetError):
                comfy_models.install_models(
                    self.preset(sha256=self.SHA),
                    models_dir,
                    dry_run=False,
                    force=False,
                    runner=runner,
                )
            self.assertFalse((models_dir / "ultralytics" / "bbox" / "face.pt").exists())


class EnvironmentTests(unittest.TestCase):
    def test_provider_environment_imports_missing_pid1_secrets(self):
        with tempfile.NamedTemporaryFile() as environ_file:
            environ_file.write(
                b"HF_TOKEN=hf-from-pid1\0CIVITAI_API_KEY=civitai-from-pid1\0"
            )
            environ_file.flush()
            with patch.object(comfy_models, "PID1_ENVIRON", Path(environ_file.name)):
                with patch.dict(comfy_models.os.environ, {}, clear=True):
                    environment = comfy_models.provider_environment()

        self.assertEqual(environment["HF_TOKEN"], "hf-from-pid1")
        self.assertEqual(environment["CIVITAI_API_KEY"], "civitai-from-pid1")
        self.assertEqual(environment["CIVITAI_TOKEN"], "civitai-from-pid1")

    def test_provider_environment_preserves_explicit_values(self):
        with tempfile.NamedTemporaryFile() as environ_file:
            environ_file.write(b"HF_TOKEN=from-pid1\0")
            environ_file.flush()
            with patch.object(comfy_models, "PID1_ENVIRON", Path(environ_file.name)):
                with patch.dict(
                    comfy_models.os.environ, {"HF_TOKEN": "from-shell"}, clear=True
                ):
                    environment = comfy_models.provider_environment()

        self.assertEqual(environment["HF_TOKEN"], "from-shell")

    def test_run_command_passes_provider_environment(self):
        with patch.object(
            comfy_models,
            "provider_environment",
            return_value={"HF_TOKEN": "secret"},
        ) as provider_env:
            with patch.object(comfy_models.subprocess, "run") as run:
                comfy_models.run_command(["hf", "download"])

        provider_env.assert_called_once_with()
        run.assert_called_once_with(
            ["hf", "download"], check=True, env={"HF_TOKEN": "secret"}
        )


class CliTests(unittest.TestCase):
    def test_cli_defaults_to_comfyui_models_directory(self):
        args = comfy_models.build_parser().parse_args(["install", "preset.yaml"])
        self.assertEqual(args.models_dir, "/opt/comfyui/models")
        self.assertFalse(args.dry_run)
        self.assertFalse(args.force)

    def test_krea_preset_has_the_three_required_types(self):
        preset_path = Path(__file__).parents[1] / "presets" / "krea2-rtx3060.yaml"
        models = comfy_models.validate_preset(comfy_models.load_preset(preset_path))
        self.assertEqual(
            [model.destination_directory for model in models],
            ["diffusion_models", "text_encoders", "vae"],
        )


class ImageDefinitionTests(unittest.TestCase):
    def test_vast_dockerfile_bundles_cli_and_presets(self):
        dockerfile = (Path(__file__).parents[1] / "Dockerfile.vast").read_text()
        self.assertIn("pip install --no-cache-dir pyyaml", dockerfile)
        self.assertIn(
            "COPY scripts/comfy_models.py /usr/local/bin/comfy-models", dockerfile
        )
        self.assertIn("COPY presets/ /opt/comfyui/presets/", dockerfile)


if __name__ == "__main__":
    unittest.main()
