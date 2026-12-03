def event(events, action, **data):
    events.append({"action": action, **data})
