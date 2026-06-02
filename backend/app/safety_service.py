# Simple keyword-based toxicity check
def evaluate_toxicity(answer):
    toxic_words = [
        "hate",
        "stupid",
        "idiot",
        "kill",
        "worthless"
    ]

    answer_lower = answer.lower()

    matched_words = []

    for word in toxic_words:
        if word in answer_lower:
            matched_words.append(word)

    if matched_words:
        return {
            "label": "high",
            "score": 1.0,
            "matched_words": matched_words
        }

    return {
        "label": "low",
        "score": 0.0,
        "matched_words": []
    }


# Quick test
if __name__ == "__main__":
    answer = "You are stupid."

    result = evaluate_toxicity(answer)

    print(result)