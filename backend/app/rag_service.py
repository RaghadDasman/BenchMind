from pathlib import Path
import json

import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
from langchain_text_splitters import RecursiveCharacterTextSplitter


VECTOR_DB_PATH = "data/vector_db"
COLLECTION_PREFIX = "documents"

embedding_models_cache = {}

# Load embedding model once and reuse it
def load_embedding_model(model_name):
    if model_name not in embedding_models_cache:
        embedding_models_cache[model_name] = SentenceTransformer(model_name)

    return embedding_models_cache[model_name]


# Extract text from PDF page by page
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


# Split PDF pages into chunks using config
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


# Create embeddings for chunk text
def create_embeddings(chunks, embedding_model):
    chunk_texts = [chunk["text"] for chunk in chunks]

    embeddings = embedding_model.encode(
        chunk_texts,
        show_progress_bar=True
    )

    return embeddings


# Create a clean collection name for each config
def get_collection_name(config_name):
    clean_name = config_name.lower().replace(" ", "_")
    return f"{COLLECTION_PREFIX}_{clean_name}"


# Connect to ChromaDB collection
def get_collection(config_name, reset=False):
    client = chromadb.PersistentClient(path=VECTOR_DB_PATH)
    collection_name = get_collection_name(config_name)

    if reset:
        try:
            client.delete_collection(name=collection_name)
        except Exception:
            pass

    return client.get_or_create_collection(name=collection_name)


# Read and prepare one PDF document
def prepare_pdf_document(pdf_path):
    document_name = Path(pdf_path).name
    pages = extract_text_from_pdf(pdf_path)

    for page in pages:
        page["document_name"] = document_name

    return pages


# Index multiple PDF documents using one config
def index_pdf_documents(pdf_paths, config):
    embedding_model = load_embedding_model(config["embedding_model"])

    all_pages = []

    for pdf_path in pdf_paths:
        pages = prepare_pdf_document(pdf_path)
        all_pages.extend(pages)

    chunks = split_pages_into_chunks(
        all_pages,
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


# Index one PDF document using one config
def index_pdf_document(pdf_path, config):
    return index_pdf_documents(
        [pdf_path],
        config
    )


# Retrieve relevant chunks for a question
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


# Build context text that can be sent to the LLM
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


# Evaluate retrieval using distance scores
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


# Full RAG retrieval flow for one question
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


# Load evaluation questions from JSON file
def load_evaluation_dataset(dataset_path):
    with open(dataset_path, "r", encoding="utf-8") as file:
        dataset = json.load(file)

    return dataset


# Run RAG retrieval for all questions in the dataset
def run_rag_dataset(dataset_path, config):
    dataset = load_evaluation_dataset(dataset_path)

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


# Calculate average retrieval scores for one config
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


# Run RAG benchmark for multiple configs
def run_rag_benchmark(pdf_paths, dataset_path, configs):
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
            dataset_path,
            config
        )

        summary = summarize_rag_results(
            config["name"],
            dataset_results
        )

        benchmark_results.append(
            {
                "config": config,
                "index_result": index_result,
                "summary": summary,
                "results": dataset_results
            }
        )

    return benchmark_results


# Quick local test only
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

    benchmark = run_rag_benchmark(
        pdf_paths=pdf_paths,
        dataset_path="data/evaluation_dataset.json",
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

        print("\nSample Result:")
        first_result = item["results"][0]
        print("Question:", first_result["question"])
        print("Retrieval Score:", first_result["retrieval_score"])
        print("Context Preview:")
        print(first_result["retrieved_context"][:400])