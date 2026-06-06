import json
from litellm import completion


PREDEFINED_DOMAINS = [
    "Healthcare",
    "Finance",
    "Education",
    "Legal",
    "HR",
    "Customer Support",
    "General Knowledge"
]


# Save dataset as JSON
def save_dataset(dataset, output_path):
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(dataset, file, ensure_ascii=False, indent=2)


# Load uploaded dataset
def load_uploaded_dataset(dataset_path):
    with open(dataset_path, "r", encoding="utf-8") as file:
        return json.load(file)


# Generate synthetic dataset from predefined or custom domain
def generate_synthetic_dataset(
    domain,
    num_questions=10,
    difficulty="medium",
    model_name="gpt-4o-mini"
):
    prompt = f"""
You are creating an evaluation dataset for an LLM evaluation platform.

Domain: {domain}
Difficulty: {difficulty}
Number of questions: {num_questions}

Generate question-answer pairs for evaluating LLM responses.

Rules:
- Return only valid JSON.
- Do not include markdown.
- Expected answers should be short and factual.
- Use this exact format:

[
  {{
    "id": "q1",
    "question": "...",
    "expected_answer": "...",
    "domain": "{domain}",
    "difficulty": "{difficulty}"
  }}
]
"""

    response = completion(
        model=model_name,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ]
    )

    content = response["choices"][0]["message"]["content"].strip()

    if content.startswith("```json"):
        content = content.replace("```json", "").replace("```", "").strip()

    elif content.startswith("```"):
        content = content.replace("```", "").strip()

    try:
        dataset = json.loads(content)
    except json.JSONDecodeError:
        print("Raw LLM response:")
        print(content)
        raise ValueError("Generated dataset is not valid JSON.")

    return dataset


# Preview first rows
def preview_dataset(dataset, limit=5):
    return dataset[:limit]


if __name__ == "__main__":

    dataset = generate_synthetic_dataset(
        domain="Healthcare",
        num_questions=5,
        difficulty="medium"
    )

    print(dataset)

    save_dataset(
        dataset,
        "data/generated_healthcare_dataset.json"
    )

    print("\nDataset saved successfully.")