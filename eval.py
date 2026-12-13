from resolveai.graph import GRAPH

CASES = [
    ({"order_id": "ORD-1001", "customer_message": "Please refund my recent order"}, "approved"),
    ({"order_id": "ORD-1002", "customer_message": "I need a refund"}, "escalated"),
    ({"order_id": "ORD-1003", "customer_message": "Please refund this purchase"}, "rejected"),
    ({"order_id": "ORD-1004", "customer_message": "Refund this order"}, "escalated"),
    ({"order_id": "ORD-1005", "customer_message": "I want my money back"}, "rejected"),
    ({"order_id": "ORD-9999", "customer_message": "Refund please"}, "rejected"),
]

results = []
costs = []
for request, expected in CASES:
    result = GRAPH.invoke({"request": request, "trace": [], "cost_cents": 0}, config={"recursion_limit": 10})
    results.append((result["outcome"], expected))
    costs.append(result.get("cost_cents", 0))

correct = sum(actual == expected for actual, expected in results)
actual_escalations = sum(actual == "escalated" for actual, _ in results)
correct_escalations = sum(actual == expected == "escalated" for actual, expected in results)
auto_solved = sum(actual == "approved" for actual, _ in results)
print(f"accuracy: {correct / len(results) * 100:.1f}%")
print(f"solved_without_human: {auto_solved / len(results) * 100:.1f}%")
print(f"escalation_precision: {correct_escalations / max(1, actual_escalations) * 100:.1f}%")
print(f"average_tool_cost_units: {sum(costs) / len(costs):.1f}")
