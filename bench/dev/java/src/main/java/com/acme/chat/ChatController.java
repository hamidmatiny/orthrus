package com.acme.chat;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ChatController {

    private final ChatClient chatClient;

    public ChatController(ChatClient.Builder builder) {
        this.chatClient = builder.build();
    }

    @GetMapping("/weather")
    public String weather(@RequestParam String city) {
        return chatClient.prompt()
                .user("What should I wear in " + city + " today?")
                .tools(new WeatherTools())
                .call()
                .content();
    }

    @GetMapping("/joke")
    public String joke() {
        return chatClient.prompt()
                .user("Tell me a short joke")
                .call()
                .content();
    }
}
