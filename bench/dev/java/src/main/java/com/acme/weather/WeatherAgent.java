package com.acme.weather;

import com.google.adk.agents.LlmAgent;
import com.google.adk.tools.FunctionTool;
import java.util.Map;

public class WeatherAgent {

    public static Map<String, String> getForecast(String city) {
        return Map.of("city", city, "forecast", "rain");
    }

    public static final LlmAgent ROOT_AGENT = LlmAgent.builder()
            .name("weather-agent")
            .model("gemini-3.5-flash")
            .instruction("Answer forecast questions.")
            .tools(FunctionTool.create(WeatherAgent.class, "getForecast"))
            .build();
}
