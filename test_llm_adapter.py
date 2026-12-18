import time
from vision_core.llm.adapter import LLMAdapter

class MockException(Exception):
    pass

class MockMessage:
    def __init__(self, content):
        self.content = content

class MockChoice:
    def __init__(self, message):
        self.message = message

class MockResponse:
    def __init__(self, content):
        self.choices = [MockChoice(MockMessage(content))]

class MockCompletions:
    def __init__(self):
        self.call_count = 0

    def create(self, model, messages, max_tokens):
        self.call_count += 1
        if self.call_count == 1:
            raise MockException("429 Too Many Requests. Please try again in 1.5s.")
        elif self.call_count == 2:
            raise MockException("503 Service Unavailable")
        return MockResponse('```json\n{"goal_id": "test"}\n```')

class MockChat:
    def __init__(self):
        self.completions = MockCompletions()

class MockClient:
    def __init__(self):
        self.chat = MockChat()

def test_llm_adapter():
    client = MockClient()
    adapter = LLMAdapter(raw_client=client, provider="groq")
    # Reduce base backoff for faster testing
    adapter.base_backoff = 0.5 
    
    start_time = time.time()
    result = adapter.generate_content([{"role": "user", "content": "hello"}])
    elapsed = time.time() - start_time
    
    print(f"Elapsed time: {elapsed:.2f}s")
    assert '{"goal_id": "test"}' in result
    assert client.chat.completions.call_count == 3
    # Wait for 1.5s (Retry-After) + 1.0s (exponential backoff for attempt 1) = ~2.5s minimum
    assert elapsed > 2.0
    print("ALL TESTS PASSED: LLM Adapter successfully backed off and normalized response.")

if __name__ == "__main__":
    test_llm_adapter()
