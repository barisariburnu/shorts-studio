import unittest
from copy import deepcopy

from engine import core, metadata


class EnglishDescriptions(unittest.TestCase):
    def test_ready_workplace_description_leads_with_the_viewers_problem(self):
        slug = "the-second-reply"
        script = core.read(core.CHANNELS / slug / "episodes/0001.json")
        original = deepcopy(script)
        opening, _, rest = metadata.description(slug, core.profile(slug), script).partition("?")
        self.assertIn("prioritize two urgent deadlines", opening)
        self.assertIn("a draft", rest)
        self.assertEqual(script, original)

    def test_retired_prayer_uses_catalog_and_keeps_its_exact_reference(self):
        slug = "daybreak-prayer"
        script = {"title": "A Morning Prayer When the Bills Are Piling Up", "retired": True}
        description = metadata.description(slug, core.profile(slug), script)
        self.assertIn("morning prayer for financial stress", description)
        self.assertEqual(description.count("Philippians 4:6"), 1)

    def test_every_ready_episode_has_its_own_description(self):
        for slug in ("the-second-reply", "daybreak-prayer"):
            cfg = core.profile(slug)
            descriptions = set()
            for path in (core.CHANNELS / slug / "episodes").glob("*.json"):
                script = core.read(path)
                with self.subTest(slug=slug, episode=path.stem):
                    description = metadata.description(slug, cfg, script)
                    self.assertNotIn(description, descriptions)
                    self.assertNotEqual(description, script["description"])
                    if "verse" in script:
                        self.assertEqual(description.count(script["verse"]), 1)
                    descriptions.add(description)

    def test_commissioned_script_supplies_its_own_public_description(self):
        slug = "daybreak-prayer"
        script = {"title": "A Prayer When Your Neighbor Moves Away",
                  "description": "A morning prayer as you say goodbye to a neighbor. Inspired by Romans 12:18."}
        self.assertEqual(metadata.description(slug, core.profile(slug), script), script["description"])

    def test_other_channels_keep_their_script_description(self):
        slug = "ayetlerden-hikayeler"
        script = {"description": "Türkçe bölüm açıklaması."}
        self.assertEqual(metadata.description(slug, {}, script), script["description"])

    def test_retired_story_outside_the_catalog_has_no_supported_description(self):
        slug = "the-second-reply"
        script = {"title": "A Teammate Changes Your Slides", "retired": True}
        self.assertEqual(metadata.description(slug, core.profile(slug), script), "")
