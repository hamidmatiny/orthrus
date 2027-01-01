package dev.example.coder.llm;

import com.anthropic.client.AnthropicClient;
import com.anthropic.client.okhttp.AnthropicOkHttpClient;

public final class ModelClient {
    private final AnthropicClient client = AnthropicOkHttpClient.fromEnv();

    public AnthropicClient client() {
        return client;
    }
}
