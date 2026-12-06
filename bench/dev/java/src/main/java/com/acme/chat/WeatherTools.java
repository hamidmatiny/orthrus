package com.acme.chat;

import org.springframework.ai.tool.annotation.Tool;

public class WeatherTools {

    @Tool(description = "Current temperature in a city")
    String currentTemperature(String city) {
        return "18C";
    }
}
