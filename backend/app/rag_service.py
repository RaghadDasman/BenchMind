from pathlib import Path
import json

import chromadb
from litellm import completion
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.dataset_service import generate_synthetic_dataset, save_dataset


VECTOR_DB_PATH = "data/vector_db"
COLLECTION_PREFIX = "documents"

embedding_models_cache = {}


def load_embedding_model(model_name):
    if model_name not in embedding_models_cache:
        embedding_models_cache[model_name] = SentenceTransformer(model_name)

    return embedding_models_cache[model_name]


def extract_text_from_pdf(pdf_path):
    reader = PdfReader(pdf_path)
    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text()

        if page_text:
            pages.append(
                {
                    "page_number": page_number,
                    "text": page_text
                }
            )

    return pages


def prepare_pdf_document(pdf_path):
    document_name = Path(pdf_path).name
    pages = extract_text_from_pdf(pdf_path)

    for page in pages:
        page["document_name"] = document_name

    return pages


def load_documents(pdf_paths):
    all_pages = []

    for pdf_path in pdf_paths:
        pages = prepare_pdf_document(pdf_path)
        all_pages.extend(pages)

    return all_pages


def split_pages_into_chunks(pages, chunk_size, chunk_overlap):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ".", " ", ""]
    )

    chunks = []

    for page in pages:
        page_chunks = splitter.split_text(page["text"])

        for chunk in page_chunks:
            chunks.append(
                {
                    "text": chunk,
                    "page_number": page["page_number"],
                    "document_name": page["document_name"]
                }
            )

    return chunks


def create_embeddings(chunks, embedding_model):
    chunk_texts = [chunk["text"] for chunk in chunks]

    embeddings = embedding_model.encode(
        chunk_texts,
        show_progress_bar=True
    )

    return embeddings


def get_collection_name(config_name):
    clean_name = config_name.lower().replace(" ", "_")
    return f"{COLLECTION_PREFIX}_{clean_name}"


def get_collection(config_name, reset=False):
    client = chromadb.PersistentClient(path=VECTOR_DB_PATH)
    collection_name = get_collection_name(config_name)

    if reset:
        try:
            client.delete_collection(name=collection_name)
        except Exception:
            pass

    return client.get_or_create_collection(name=collection_name)


def index_pdf_documents(pdf_paths, config):
    embedding_model = load_embedding_model(config["embedding_model"])

    pages = load_documents(pdf_paths)

    chunks = split_pages_into_chunks(
        pages,
        chunk_size=config["chunk_size"],
        chunk_overlap=config["chunk_overlap"]
    )

    embeddings = create_embeddings(
        chunks,
        embedding_model
    )

    collection = get_collection(
        config["name"],
        reset=True
    )

    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        document_name = chunk["document_name"]

        collection.add(
            ids=[f"{document_name}_{config['name']}_chunk_{i}"],
            documents=[chunk["text"]],
            embeddings=[embedding.tolist()],
            metadatas=[
                {
                    "document_name": document_name,
                    "config_name": config["name"],
                    "chunk_index": i,
                    "page_number": chunk["page_number"],
                    "embedding_model": config["embedding_model"],
                    "chunk_size": config["chunk_size"],
                    "chunk_overlap": config["chunk_overlap"]
                }
            ]
        )

    return {
        "config_name": config["name"],
        "documents_count": len(pdf_paths),
        "documents": [Path(pdf_path).name for pdf_path in pdf_paths],
        "chunks_count": len(chunks),
        "stored_chunks": collection.count()
    }


def index_pdf_document(pdf_path, config):
    return index_pdf_documents(
        [pdf_path],
        config
    )


def retrieve_context(question, config):
    embedding_model = load_embedding_model(config["embedding_model"])

    collection = get_collection(
        config["name"],
        reset=False
    )

    question_embedding = embedding_model.encode(question)

    results = collection.query(
        query_embeddings=[question_embedding.tolist()],
        n_results=config["top_k"]
    )

    return {
        "question": question,
        "config_name": config["name"],
        "documents": results["documents"][0],
        "metadata": results["metadatas"][0],
        "distances": results["distances"][0]
    }


def build_rag_context(retrieved_results):
    context_parts = []

    for document, metadata in zip(
        retrieved_results["documents"],
        retrieved_results["metadata"]
    ):
        source = (
            f"Source: {metadata['document_name']} | "
            f"Page: {metadata['page_number']} | "
            f"Chunk: {metadata['chunk_index']} | "
            f"Config: {metadata['config_name']}"
        )

        context_parts.append(f"{source}\n{document}")

    return "\n\n---\n\n".join(context_parts)


def evaluate_retrieval(retrieved_results):
    distances = retrieved_results["distances"]

    best_distance = min(distances)
    avg_distance = sum(distances) / len(distances)
    worst_distance = max(distances)

    if avg_distance < 0.70 and worst_distance < 0.75:
        quality = "High"
    elif avg_distance < 0.90 and worst_distance < 1.00:
        quality = "Medium"
    else:
        quality = "Low"

    return {
        "best_distance": round(best_distance, 3),
        "avg_distance": round(avg_distance, 3),
        "worst_distance": round(worst_distance, 3),
        "retrieval_quality": quality
    }


def run_rag_retrieval(question, config):
    retrieved_results = retrieve_context(
        question,
        config
    )

    context = build_rag_context(
        retrieved_results
    )

    retrieval_score = evaluate_retrieval(
        retrieved_results
    )

    return {
        "question": question,
        "config_name": config["name"],
        "retrieved_context": context,
        "sources": retrieved_results["metadata"],
        "distances": retrieved_results["distances"],
        "retrieval_score": retrieval_score
    }


def load_evaluation_dataset(dataset_path):
    with open(dataset_path, "r", encoding="utf-8") as file:
        dataset = json.load(file)

    return dataset


def save_evaluation_dataset(dataset, output_path):
    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(dataset, file, ensure_ascii=False, indent=2)


def build_document_generation_context(pdf_paths, max_characters=12000):
    pages = load_documents(pdf_paths)

    context_parts = []

    for page in pages:
        source = (
            f"Source: {page['document_name']} | "
            f"Page: {page['page_number']}"
        )

        context_parts.append(f"{source}\n{page['text']}")

    full_context = "\n\n---\n\n".join(context_parts)

    return full_context[:max_characters]


def generate_evaluation_dataset_from_documents(
    pdf_paths,
    num_questions=5,
    difficulty="medium",
    model_name="gpt-4o-mini"
):
    document_context = build_document_generation_context(pdf_paths)

    prompt = f"""
You are generating an evaluation dataset for a RAG evaluation platform.

Use only the provided document content.

Generate {num_questions} question-answer pairs.
Difficulty: {difficulty}

Rules:
- Questions must be answerable from the document content.
- Expected answers must be short and factual.
- Do not invent information.
- Return only valid JSON.
- Do not include markdown.
- JSON format:
[
  {{
    "id": "q1",
    "question": "...",
    "expected_answer": "..."
  }}
]

Document content:
{document_context}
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
        print("\nRaw LLM Response:")
        print(content)
        raise ValueError("LLM response was not valid JSON after cleaning.")

    return dataset


def run_rag_dataset(dataset, config):
    results = []

    for item in dataset:
        question = item["question"]

        rag_result = run_rag_retrieval(
            question,
            config
        )

        results.append(
            {
                "id": item.get("id"),
                "question": question,
                "expected_answer": item.get("expected_answer"),
                "config_name": config["name"],
                "retrieved_context": rag_result["retrieved_context"],
                "sources": rag_result["sources"],
                "distances": rag_result["distances"],
                "retrieval_score": rag_result["retrieval_score"]
            }
        )

    return results


def run_rag_dataset_from_file(dataset_path, config):
    dataset = load_evaluation_dataset(dataset_path)

    return run_rag_dataset(
        dataset,
        config
    )


def summarize_rag_results(config_name, results):
    avg_distances = [
        result["retrieval_score"]["avg_distance"]
        for result in results
    ]

    average_distance = sum(avg_distances) / len(avg_distances)

    if average_distance < 0.70:
        quality = "High"
    elif average_distance < 0.90:
        quality = "Medium"
    else:
        quality = "Low"

    return {
        "config_name": config_name,
        "average_distance": round(average_distance, 3),
        "overall_retrieval_quality": quality,
        "total_questions": len(results)
    }


def detect_domain_mismatch(summary):
    if (
        summary["overall_retrieval_quality"] == "Low"
        and summary["average_distance"] > 1.0
    ):
        return {
            "warning": True,
            "message": (
                "The generated evaluation dataset may not match "
                "the uploaded documents. Please ensure that the "
                "selected domain and uploaded documents belong "
                "to the same topic."
            )
        }

    return {
        "warning": False,
        "message": None
    }


def run_rag_benchmark(pdf_paths, dataset, configs):
    benchmark_results = []

    for config in configs:
        print("\n==============================")
        print("Running:", config["name"])
        print("==============================")

        index_result = index_pdf_documents(
            pdf_paths,
            config
        )

        dataset_results = run_rag_dataset(
            dataset,
            config
        )

        summary = summarize_rag_results(
            config["name"],
            dataset_results
        )

        warning = detect_domain_mismatch(summary)

        benchmark_results.append(
            {
                "config": config,
                "index_result": index_result,
                "summary": summary,
                "warning": warning,
                "results": dataset_results
            }
        )

    return benchmark_results


def run_rag_benchmark_from_file(pdf_paths, dataset_path, configs):
    dataset = load_evaluation_dataset(dataset_path)

    return run_rag_benchmark(
        pdf_paths,
        dataset,
        configs
    )


def run_rag_benchmark_from_generated_dataset(
    pdf_paths,
    configs,
    num_questions=5,
    difficulty="medium",
    generation_model="gpt-4o-mini",
    save_path=None
):
    dataset = generate_evaluation_dataset_from_documents(
        pdf_paths=pdf_paths,
        num_questions=num_questions,
        difficulty=difficulty,
        model_name=generation_model
    )

    if save_path:
        save_evaluation_dataset(
            dataset,
            save_path
        )

    return run_rag_benchmark(
        pdf_paths,
        dataset,
        configs
    )


if __name__ == "__main__":
    test_configs = [
        {
            "name": "Config A",
            "chunk_size": 800,
            "chunk_overlap": 120,
            "top_k": 1,
            "embedding_model": "all-MiniLM-L6-v2"
        },
        {
            "name": "Config B",
            "chunk_size": 500,
            "chunk_overlap": 80,
            "top_k": 2,
            "embedding_model": "all-MiniLM-L6-v2"
        }
    ]

    pdf_paths = [
        "data/test.pdf"
    ]

    # Option 1: user uploads evaluation dataset
    # benchmark = run_rag_benchmark_from_file(
    #     pdf_paths=pdf_paths,
    #     dataset_path="data/evaluation_dataset.json",
    #     configs=test_configs
    # )

    # Option 2: system generates evaluation dataset from documents
    # benchmark = run_rag_benchmark_from_generated_dataset(
    #     pdf_paths=pdf_paths,
    #     configs=test_configs,
    #     num_questions=5,
    #     difficulty="medium",
    #     generation_model="gpt-4o-mini",
    #     save_path="data/generated_evaluation_dataset.json"
    # )

    # Option 3: system generates synthetic dataset by domain
    dataset = generate_synthetic_dataset(
        domain="Healthcare",
        num_questions=5,
        difficulty="medium"
    )

    save_dataset(
        dataset,
        "data/generated_healthcare_dataset.json"
    )

    benchmark = run_rag_benchmark(
        pdf_paths=pdf_paths,
        dataset=dataset,
        configs=test_configs
    )

    print("\n\nRAG Benchmark Summary")
    print("=====================")

    for item in benchmark:
        print("\nConfig:", item["summary"]["config_name"])
        print("Documents:", item["index_result"]["documents"])
        print("Chunks:", item["index_result"]["chunks_count"])
        print("Average Distance:", item["summary"]["average_distance"])
        print("Overall Quality:", item["summary"]["overall_retrieval_quality"])
        print("Total Questions:", item["summary"]["total_questions"])

        if item["warning"]["warning"]:
            print("\nWarning:")
            print(item["warning"]["message"])

        print("\nSample Result:")
        first_result = item["results"][0]
        print("Question:", first_result["question"])
        print("Expected Answer:", first_result["expected_answer"])
        print("Retrieval Score:", first_result["retrieval_score"])
        print("Context Preview:")
        print(first_result["retrieved_context"][:400])