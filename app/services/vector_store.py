import os
import shutil
from langchain_community.vectorstores import Chroma
from langchain_openai import OpenAIEmbeddings

class VectorStoreManager:
    """Manages index operations and lazy vector query operations on local Chroma DB storage."""

    def __init__(self):
        self._db = None
        self._embeddings = None

    def _get_embeddings(self):
        """Lazily instantiates the OpenAI embeddings vectorizer with validation."""
        if not self._embeddings:
            api_key = None
            try:
                from flask import current_app
                if current_app:
                    api_key = current_app.config.get('OPENAI_API_KEY')
            except (ImportError, RuntimeError):
                pass
            
            if not api_key:
                api_key = os.environ.get('OPENAI_API_KEY')
                
            if not api_key or api_key == "sk-proj-..." or "MY_" in api_key:
                raise ValueError(
                    "Missing system credential: 'OPENAI_API_KEY' is either unconfigured or a placeholder in the secrets dashboard. "
                    "Please configure a valid API key from OpenAI inside your Settings/Secrets tab to proceed with document embedding."
                )
            # Default to text-embedding-3-small to optimize costs and performance
            self._embeddings = OpenAIEmbeddings(
                openai_api_key=api_key,
                model="text-embedding-3-small"
            )
        return self._embeddings

    def _get_db(self):
        """Lazily establishes a connection handle to local ChromaDB with persistence."""
        if not self._db:
            persist_dir = None
            try:
                from flask import current_app
                if current_app:
                    persist_dir = current_app.config.get('CHROMA_PATH') or current_app.config.get('CHROMA_PERSIST_DIR')
            except (ImportError, RuntimeError):
                pass
                
            if not persist_dir:
                persist_dir = os.environ.get('CHROMA_PERSIST_DIR', 'instance/chroma_db')
                
            os.makedirs(persist_dir, exist_ok=True)
            try:
                embeddings = self._get_embeddings()
                self._db = Chroma(
                    persist_directory=persist_dir,
                    embedding_function=embeddings
                )
            except Exception as e:
                # Log traceback and re-raise contextually
                print(f"[VectorStoreManager] Database initialization failed: {str(e)}")
                raise e
        return self._db

    def add_document_chunks(self, document_id, chunks, filetype='policy', framework=None, filename=''):
        """Embeds and uploads text chunk partitions indexed with detailed filtering metadata."""
        if not chunks:
            return False
            
        db = self._get_db()
        
        # Build metadata profile dictionary mapping for every block segment
        metadata_list = []
        for i, _ in enumerate(chunks):
            metadata_list.append({
                "document_id": str(document_id),
                "filetype": filetype,           # 'policy' (user Org doc) or 'regulation' (official State doc)
                "framework": framework or "unknown", # 'edo_digital', 'ndpa_2023', 'ndpr_2019'
                "filename": filename,
                "chunk_index": i
            })

        # Insert chunks and persist to local vector database
        db.add_texts(
            texts=chunks,
            metadatas=metadata_list
        )
        return True

    def similarity_search(self, query, filetype=None, framework=None, top_k=4):
        """Executes a metadata-filtered semantic similarity search over document chunks."""
        db = self._get_db()
        
        # Build logical metadata dictionary filters
        search_filter = {}
        if filetype:
            search_filter["filetype"] = filetype
        if framework:
            search_filter["framework"] = framework

        # Run vector search
        results = db.similarity_search(
            query,
            k=top_k,
            filter=search_filter if search_filter else None
        )
        
        # Convert documents back to clean python representations
        structured_matches = []
        for doc in results:
            structured_matches.append({
                "text": doc.page_content,
                "metadata": doc.metadata
            })
            
        return structured_matches

    def purge_document_records(self, document_id):
        """Deletes vector references related to a specific database document."""
        # Note: Chroma allows deletion via specific document ID metadata filters
        db = self._get_db()
        try:
            # Recreate vector database safely to clean indexes if specific purge functions mismatch
            db.delete(where={"document_id": str(document_id)})
            return True
        except Exception as e:
            print(f"[VectorStoreManager] Direct purge warning (safe to ignore if db is fresh): {str(e)}")
            return False
            
    def reset_vector_store(self):
        """Hard purges the entire vector store database directory for diagnostic updates."""
        persist_dir = None
        try:
            from flask import current_app
            if current_app:
                persist_dir = current_app.config.get('CHROMA_PATH') or current_app.config.get('CHROMA_PERSIST_DIR')
        except (ImportError, RuntimeError):
            pass
            
        if not persist_dir:
            persist_dir = os.environ.get('CHROMA_PERSIST_DIR', 'instance/chroma_db')
            
        if os.path.exists(persist_dir):
            shutil.rmtree(persist_dir)
        self._db = None
        self._embeddings = None
