package main

import (
	"context"
	"log"
	"os"

	"google.golang.org/adk/v2/agent"
	"google.golang.org/adk/v2/agent/llmagent"
	"google.golang.org/adk/v2/model/gemini"
	"google.golang.org/adk/v2/tool"
	"google.golang.org/adk/v2/tool/functiontool"
	"google.golang.org/genai"
)

type TicketArgs struct {
	Title    string `json:"title"`
	Priority string `json:"priority"`
}

type TicketResult struct {
	ID string `json:"id"`
}

func openTicket(ctx agent.Context, args TicketArgs) (TicketResult, error) {
	return TicketResult{ID: "T-" + args.Priority}, nil
}

func main() {
	ctx := context.Background()
	model, err := gemini.NewModel(ctx, "gemini-3.5-flash", &genai.ClientConfig{APIKey: os.Getenv("HELPDESK_GEMINI_KEY")})
	if err != nil {
		log.Fatal(err)
	}
	ticketTool, err := functiontool.New(functiontool.Config{
		Name:        "open_ticket",
		Description: "Open a helpdesk ticket",
	}, openTicket)
	if err != nil {
		log.Fatal(err)
	}
	helpdesk, err := llmagent.New(llmagent.Config{
		Name:        "helpdesk",
		Description: "Files helpdesk tickets",
		Model:       model,
		Instruction: "Open a ticket for every hardware fault the user reports.",
		Tools:       []tool.Tool{ticketTool},
	})
	if err != nil {
		log.Fatal(err)
	}
	_ = helpdesk
}
