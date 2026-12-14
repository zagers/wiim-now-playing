from wiim_art.covers import CoverCache, candidate_urls


def test_cache_evicts_oldest():
    cache = CoverCache(max_items=2)
    cache.put(("a", "b", "c"), b"1")
    cache.put(("d", "e", "f"), b"2")
    cache.put(("g", "h", "i"), b"3")
    assert cache.get(("a", "b", "c")) is None
    assert cache.get(("g", "h", "i")) == b"3"


def test_candidate_urls_are_https_and_encoded():
    urls = candidate_urls("A & B", "C/D")
    assert all(u.startswith("https://") for u in urls)
    assert any("A%20%26%20B" in u for u in urls)
