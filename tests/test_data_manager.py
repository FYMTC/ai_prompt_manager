import tempfile

from prompt_manager.core.data_manager import DataManager


def test_data_manager_crud_and_fk_cascade():
    with tempfile.TemporaryDirectory() as tmp:
        dm = DataManager(base_dir=tmp)

        p1, is_new = dm.add_prompt("masterpiece", "杰作", "positive")
        assert is_new is True
        assert p1["en"] == "masterpiece"

        p2, _ = dm.add_prompt("worst quality", "最差质量", "negative")
        prompts_pos = dm.get_prompts(prompt_type="positive")
        prompts_neg = dm.get_prompts(prompt_type="negative")
        assert [p["id"] for p in prompts_pos] == [p1["id"]]
        assert [p["id"] for p in prompts_neg] == [p2["id"]]

        g = dm.add_group("通用", [p1["id"], p2["id"]], image_path=None, tags=["质量", "通用"])
        assert g is not None

        groups = dm.get_groups()
        assert len(groups) == 1
        assert set(groups[0]["prompt_ids"]) == {p1["id"], p2["id"]}

        # Delete prompt -> group_prompts should cascade-delete the relation row.
        dm.delete_prompt(p2["id"])
        groups2 = dm.get_groups()
        assert len(groups2) == 1
        assert set(groups2[0]["prompt_ids"]) == {p1["id"]}

