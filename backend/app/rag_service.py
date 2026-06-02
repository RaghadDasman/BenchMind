from pypdf import PdfReader
from sentence_transformers import SentenceTransformer
import chromadb


# Extract text from PDF
def extract_text_from_pdf(pdf_path):
    text = ""

    reader = PdfReader(pdf_path)

    for page in reader.pages:
        page_text = page.extract_text()

        if page_text:
            text += page_text + "\n"

    return text


# Split text into word-based chunks with overlap
def split_text_into_chunks(text, chunk_size=250, overlap=50):
    words = text.split()
    chunks = []

    start = 0

    while start < len(words):
        end = start + chunk_size
        chunk_words = words[start:end]

        chunk = " ".join(chunk_words)
        chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


# Convert chunks into embeddings
def create_embeddings(chunks):
    model = SentenceTransformer("all-MiniLM-L6-v2")
    embeddings = model.encode(chunks)

    return embeddings


# Store chunks in persistent ChromaDB with metadata
def store_chunks_in_chromadb(chunks, embeddings, document_name="test.pdf"):
    client = chromadb.PersistentClient(path="data/vector_db")

    collection = client.get_or_create_collection(
        name="documents"
    )

    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        collection.add(
            ids=[f"{document_name}_chunk_{i}"],
            documents=[chunk],
            embeddings=[embedding.tolist()],
            metadatas=[
                {
                    "document_name": document_name,
                    "chunk_index": i
                }
            ]
        )

    return collection


# Retrieve the most relevant chunks with metadata
def retrieve_chunks(question, collection, top_k=1):
    model = SentenceTransformer("all-MiniLM-L6-v2")

    question_embedding = model.encode(question)

    results = collection.query(
        query_embeddings=[question_embedding.tolist()],
        n_results=top_k
    )

    return {
        "documents": results["documents"][0],
        "metadata": results["metadatas"][0],
        "distances": results["distances"][0]
    }


# Build context from retrieved chunks
def build_rag_context(retrieved_chunks):
    context = "\n\n".join(retrieved_chunks)

    return context


# Quick test
if __name__ == "__main__":
    text = extract_text_from_pdf("data/test.pdf")

    chunks = split_text_into_chunks(
        text,
        chunk_size=250,
        overlap=50
    )

    embeddings = create_embeddings(chunks)

    collection = store_chunks_in_chromadb(
        chunks,
        embeddings
    )

    question = "Who wrote Federalist 1?"

    retrieved_results = retrieve_chunks(
        question,
        collection,
        top_k=1
    )

    context = build_rag_context(
        retrieved_results["documents"]
    )

    print("Number of chunks:", len(chunks))

    print("\nQuestion:")
    print(question)

    print("\nRetrieved Sources:")
    for meta, distance in zip(
        retrieved_results["metadata"],
        retrieved_results["distances"]
    ):
        print(meta, "distance:", distance)

    print("\nContext:\n")
    print(context[:1500])