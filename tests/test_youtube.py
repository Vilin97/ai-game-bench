from bench.youtube import _code_from


def test_only_the_final_address_of_this_sign_in_is_accepted():
    assert _code_from(" http://localhost:8765/?state=s1&code=4/abc&scope=x\n", "s1") == "4/abc"
    assert _code_from("localhost:8765/?state=s1&code=4%2Fabc", "s1") == "4/abc"
    assert _code_from("http://localhost:8765/?state=other&code=4/abc", "s1") is None
    assert _code_from("https://accounts.google.com/signin/oauth/v3/warning?state=s1&code=x", "s1") is None
    assert _code_from("http://localhost:8765/?error=access_denied&state=s1", "s1") is None
    assert _code_from("", "s1") is None
