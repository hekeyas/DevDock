import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.services import agent_settings, model_catalog
from app.services.errors import DesktopError


class AgentSettingsTests(unittest.TestCase):
    def test_saved_key_is_encrypted_and_bound_to_endpoint_and_revision(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(
                agent_settings, "filename", return_value=Path(tmp) / "prefs.json"
            ),
        ):
            draft = model_catalog.ImportModel(
                provider="openai-compatible",
                base_url="https://example.invalid/v1",
                model="demo",
                api_key="fixture-key",
            )
            with patch(
                "app.services.agent_model.structured", return_value={"status": "ok"}
            ):
                public = model_catalog.import_model(draft)
            self.assertNotIn("fixture-key", json.dumps(public))
            self.assertNotIn(b"fixture-key", model_catalog.paths()[0].read_bytes())
            self.assertEqual(
                model_catalog.read().connection().api_key.get_secret_value(),
                "fixture-key",
            )
            with self.assertRaises(DesktopError):
                model_catalog.resolve(draft, draft.model)
            with self.assertRaises(DesktopError):
                model_catalog.resolve(
                    draft.model_copy(
                        update={
                            "api_key": None,
                            "source": public["default"],
                            "revision": public["revision"],
                            "base_url": "https://other.invalid",
                        }
                    ),
                    "demo",
                )

    def test_old_settings_keep_transport_but_leave_global_roles_behind(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(
                agent_settings, "filename", return_value=Path(tmp) / "legacy.json"
            ),
        ):
            agent_settings.filename().write_text(
                json.dumps({"model": "default", "project": {"instructions": "old"}})
            )
            self.assertEqual(model_catalog.read().connection().model, "default")
            self.assertEqual(model_catalog.read().connection().project.instructions, "")
