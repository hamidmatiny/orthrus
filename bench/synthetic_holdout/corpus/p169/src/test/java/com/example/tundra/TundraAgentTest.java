package com.example.tundra;

import com.google.adk.agents.LlmAgent;
import org.junit.jupiter.api.Test;

class TundraAgentTest {
    @Test
    void builds() {
        LlmAgent a = LlmAgent.builder().name("tundra-test").build();
    }
}
