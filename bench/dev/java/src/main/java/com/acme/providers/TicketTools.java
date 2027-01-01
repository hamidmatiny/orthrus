package com.acme.providers;

import dev.langchain4j.agent.tool.Tool;

public class TicketTools {

    @Tool("Returns the status of a support ticket")
    public String ticketStatus(String ticketId) {
        return "open";
    }
}
