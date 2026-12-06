package com.example.rivet;

import com.google.adk.agents.LlmAgent;
import org.junit.jupiter.api.Test;

class RivetAgentTest {
    @Test
    void builds() {
        LlmAgent a = LlmAgent.builder().name("rivet-test").build();
    }
}
