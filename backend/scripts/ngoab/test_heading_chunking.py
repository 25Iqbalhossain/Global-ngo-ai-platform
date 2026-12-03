import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ngoab.vectordb.opensearch_store import OpenSearchStore
from ngoab.embeddings.embedding_model import EmbeddingModel
from ngoab.vectordb.retriever import Retriever
from ngoab.agents.retrieval_agent import RetrievalAgent

def run_test():
    embedder = EmbeddingModel()
    store = OpenSearchStore(dimension=embedder.dimension)
    retriever = Retriever(store, embedder)
    agent = RetrievalAgent(retriever)
    
    query = 'সোনালী ব্যাংক অ্যাকাউন্টের মাধ্যমে পেমেন্ট প্রক্রিয়ার ধাপ ১ কি'
    
    results = agent.run(query, top_k=2)
    
    with open('test_output.txt', 'w', encoding='utf-8') as f:
        f.write(f'Query: {query}\n')
        f.write('\n--- Results ---\n')
        for i, res in enumerate(results):
            f.write(f'\nResult {i+1} (Score: {res.get("score")}):\n')
            f.write(f'Heading: {res.get("section_heading")}\n')
            f.write(f'Text:\n{res.get("text")}\n')

if __name__ == '__main__':
    run_test()
