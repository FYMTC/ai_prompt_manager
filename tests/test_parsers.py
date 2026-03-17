from prompt_manager.utils.parsers import parse_mixed_input, parse_separate_input


def test_parse_separate_input_handles_chinese_punct():
    assert parse_separate_input("a，b、c, d") == ["a", "b", "c", "d"]


def test_parse_mixed_input_splits_first_chinese_boundary():
    en_list, cn_list = parse_mixed_input("artbook原画\nmasterpiece\n")
    assert en_list == ["artbook", "masterpiece"]
    assert cn_list == ["原画", ""]

