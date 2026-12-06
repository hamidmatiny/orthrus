package com.example.fjord;

import com.google.adk.agents.LlmAgent;
import org.junit.jupiter.api.Test;

class FjordAgentTest {
    @Test
    void builds() {
        LlmAgent a = LlmAgent.builder().name("fjord-test").build();
    }
}
