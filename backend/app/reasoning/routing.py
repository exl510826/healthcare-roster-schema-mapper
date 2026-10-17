def escalation_reason(result, settings):
    if result.get("status") != "ok":
        return result.get("status", "unavailable")
    if result["decision"] not in {"map", "no_valid_mapping"}:
        return "needs_review"
    if result["probability"] < settings["threshold"]:
        return "low_probability"
    if result["probability"] - result["runner_up_probability"] < settings["margin"]:
        return "low_margin"
    return None
