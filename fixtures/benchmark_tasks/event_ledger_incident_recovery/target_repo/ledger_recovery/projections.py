def daily_projection(events):
    result = {}
    for event in events:
        result[event["date"]] = result.get(event["date"], 0) + event["amount"]
    return result
