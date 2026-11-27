from wordfreq.count import top, tokenize


def test_tokenize_is_case_insensitive():
    assert tokenize("The cat, the CAT!") == ["the", "cat", "the", "cat"]


def test_top_orders_by_count_then_word():
    assert top("b a b c c c", 3) == [("c", 3), ("b", 2), ("a", 1)]


def test_top_fewer_words_than_n():
    assert top("x y", 5) == [("x", 1), ("y", 1)]


def test_apostrophes_stay_inside_words():
    assert tokenize("don't stop") == ["don't", "stop"]
