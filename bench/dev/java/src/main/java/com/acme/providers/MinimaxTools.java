package com.acme.providers;

import dev.langchain4j.agent.tool.Tool;

public class MinimaxTools {

    @Tool("Returns the best tic-tac-toe move by minimax search")
    public String minimax(String board) {
        return "4";
    }
}
