package com.example.xenon;

import com.google.adk.agents.LlmAgent;
import org.junit.jupiter.api.Test;

class XenonAgentTest {
    @Test
    void builds() {
        LlmAgent a = LlmAgent.builder().name("xenon-test").build();
    }
}
