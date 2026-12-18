import pytest
from vision_core.browser.url_resolver import URLResolver

@pytest.mark.unit
def test_url_resolver_mappings():
    resolver = URLResolver()
    
    assert resolver.resolve("gmail") == "https://mail.google.com"
    assert resolver.resolve("youtube") == "https://www.youtube.com"
    assert resolver.resolve("github") == "https://github.com"
    assert resolver.resolve("chatgpt") == "https://chat.openai.com"
    assert resolver.resolve("google") == "https://www.google.com"
    assert resolver.resolve("wikipedia") == "https://www.wikipedia.org"
    assert resolver.resolve("https://mycustomservice.io") == "https://mycustomservice.io"
