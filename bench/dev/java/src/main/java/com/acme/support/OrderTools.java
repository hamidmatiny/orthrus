package com.acme.support;

import dev.langchain4j.agent.tool.Tool;

public class OrderTools {

    @Tool("Returns the shipping status of an order")
    public String orderStatus(String orderId) {
        return "shipped";
    }

    @Tool("Creates a return label for an order")
    public String createReturnLabel(String orderId) {
        return "label-" + orderId;
    }
}
