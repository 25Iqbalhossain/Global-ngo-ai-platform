from typing import List
from ngoab.vectordb.retriever import Retriever
from ngoab.utils.logger import logger


class DocumentSearchTool:
    """
    Tool wrapper for semantic document search via vector retriever.
    Used by the Retrieval Agent.
    """

    name = "document_search"
    description = "Search the knowledge base for relevant document chunks using semantic similarity."

    def __init__(self, retriever: Retriever):
        self.retriever = retriever

    def run(self, query: str, top_k: int | None = None) -> List[dict]:
        """
        Execute a semantic search over the stored document chunks.

        Args:
            query: The search query (Bangla or English).
            top_k: Number of results to return.

        Returns:
            List of relevant chunk dicts with score and metadata.
        """
        logger.info(f"[DocumentSearchTool] Searching for: '{query}'")
        results = self.retriever.retrieve(query, top_k=top_k)
        logger.info(f"[DocumentSearchTool] Found {len(results)} result(s).")
        return results
