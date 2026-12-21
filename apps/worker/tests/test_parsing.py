import json

import pytest

from worker.workflows.dev_team.parsing import (
    branch_for_task,
    extract_json_block,
    is_approval,
    parse_repo,
    slugify,
)


class TestIsApproval:
    def test_approves(self):
        for reply in ["Approve", "approved!", "yes", "LGTM", "ok ship it", "proceed"]:
            assert is_approval(reply)

    def test_rejects(self):
        for reply in ["no", "revise it", "stop", "hold on", "No, don't ship"]:
            assert not is_approval(reply)

    def test_rejection_beats_approval(self):
        assert not is_approval("yes but change the design")

    def test_empty_is_not_approval(self):
        assert not is_approval("")
        assert not is_approval("maybe later")


class TestExtractJsonBlock:
    def test_fenced_block(self):
        text = "Here is my verdict.\n```json\n{\"verdict\": \"approve\"}\n```"
        assert extract_json_block(text) == {"verdict": "approve"}

    def test_last_block_wins(self):
        text = '```json\n{"a": 1}\n```\nmore text\n```json\n{"b": 2}\n```'
        assert extract_json_block(text) == {"b": 2}

    def test_unfenced_fallback(self):
        assert extract_json_block('looks good {"pr_number": 7}') == {"pr_number": 7}

    def test_no_json_raises(self):
        with pytest.raises(ValueError):
            extract_json_block("no structure here")

    def test_invalid_then_valid_block(self):
        text = "```json\nnot json\n```\n```json\n{\"ok\": true}\n```"
        assert extract_json_block(text) == {"ok": True}


class TestNaming:
    def test_slugify(self):
        assert slugify("Add Color Palette Mapping!") == "add-color-palette"
        assert slugify("  ") == "task"
        assert len(slugify("a" * 100)) <= 24

    def test_branch_for_task(self):
        assert branch_for_task(3, "Color Mapping") == "team/task-03-color-mapping"


class TestParseRepo:
    def test_owner_repo(self):
        assert parse_repo("kanish-h-h/ascii-art-generator") == (
            "kanish-h-h",
            "ascii-art-generator",
        )

    def test_git_suffix(self):
        assert parse_repo("https://github.com/a/b.git".split("github.com/")[-1]) == ("a", "b")
        assert parse_repo("a/b.git") == ("a", "b")

    def test_invalid(self):
        for bad in ["", "justaname", "/b", "a/"]:
            with pytest.raises(ValueError):
                parse_repo(bad)
