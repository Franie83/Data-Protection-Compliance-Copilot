import os
import shutil

from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings


class VectorStoreManager:
    """Manages Chroma indexing while retaining archived evidence."""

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
                    api_key = current_app.config.get("OPENAI_API_KEY")
            except (ImportError, RuntimeError):
                pass

            if not api_key:
                api_key = os.environ.get("OPENAI_API_KEY")

            if not api_key or api_key == "sk-proj-..." or "MY_" in api_key:
                raise ValueError(
                    "Missing system credential: 'OPENAI_API_KEY' is either "
                    "unconfigured or a placeholder in the secrets dashboard. "
                    "Please configure a valid API key from OpenAI inside your "
                    "Settings/Secrets tab to proceed with document embedding."
                )

            self._embeddings = OpenAIEmbeddings(
                openai_api_key=api_key,
                model="text-embedding-3-small",
            )
        return self._embeddings

    def _get_db(self):
        """Lazily establishes a connection handle to persistent ChromaDB storage."""
        if not self._db:
            persist_dir = None
            try:
                from flask import current_app

                if current_app:
                    persist_dir = (
                        current_app.config.get("CHROMA_PATH")
                        or current_app.config.get("CHROMA_PERSIST_DIR")
                    )
            except (ImportError, RuntimeError):
                pass

            if not persist_dir:
                persist_dir = os.environ.get(
                    "CHROMA_PERSIST_DIR", "instance/chroma_db"
                )

            os.makedirs(persist_dir, exist_ok=True)
            try:
                self._db = Chroma(
                    persist_directory=persist_dir,
                    embedding_function=self._get_embeddings(),
                )
            except Exception as exc:
                print(
                    "[VectorStoreManager] Database initialization failed: "
                    f"{exc}"
                )
                raise
        return self._db

    def add_document_chunks(
        self, document_id, chunks, filetype="policy", framework=None, filename=""
    ):
        """Embeds chunks with ownership metadata and an explicit active marker."""
        if not chunks:
            return False

        db = self._get_db()
        metadata_list = [
            {
                "document_id": str(document_id),
                "filetype": filetype,
                "framework": framework or "unknown",
                "filename": filename,
                "chunk_index": index,
                "archived": False,
            }
            for index, _ in enumerate(chunks)
        ]

        db.add_texts(texts=chunks, metadatas=metadata_list)
        return True

    def archive_document_records(self, document_id):
        """Mark a document's vectors archived without deleting retained evidence."""
        db = self._get_db()
        records = db.get(where={"document_id": str(document_id)})
        ids = records.get("ids") or []
        if not ids:
            return True

        metadatas = records.get("metadatas") or [{} for _ in ids]
        archived_metadata = []
        for metadata in metadatas:
            updated = dict(metadata or {})
            updated["archived"] = True
            archived_metadata.append(updated)

        db.update(ids=ids, metadatas=archived_metadata)
        return True

    def similarity_search(self, query, filetype=None, framework=None, top_k=4):
        """Search active vectors only; archived material remains stored but excluded."""
        db = self._get_db()
        filters = [{"archived": {"$ne": True}}]

        if filetype:
            filters.append({"filetype": filetype})
        if framework:
            filters.append({"framework": framework})

        search_filter = (
            filters[0] if len(filters) == 1 else {"$and": filters}
        )
        results = db.similarity_search(
            query,
            k=top_k,
            filter=search_filter,
        )

        return [
            {"text": doc.page_content, "metadata": doc.metadata}
            for doc in results
        ]

    def purge_document_records(self, document_id):
        """Legacy destructive helper; new application routes must archive instead."""
        db = self._get_db()
        try:
            db.delete(where={"document_id": str(document_id)})
            return True
        except Exception as exc:
            print(
                "[VectorStoreManager] Legacy vector purge warning: "
                f"{exc}"
            )
            return False

    def reset_vector_store(self):
        """Hard reset for controlled maintenance only; never use for routine archiving."""
        persist_dir = None
        try:
            from flask import current_app

            if current_app:
                persist_dir = (
                    current_app.config.get("CHROMA_PATH")
                    or current_app.config.get("CHROMA_PERSIST_DIR")
                )
        except (ImportError, RuntimeError):
            pass

        if not persist_dir:
            persist_dir = os.environ.get(
                "CHROMA_PERSIST_DIR", "instance/chroma_db"
            )

        if os.path.exists(persist_dir):
            shutil.rmtree(persist_dir)
        self._db = None
        self._embeddings = None
