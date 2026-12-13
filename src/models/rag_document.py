from src.dtos.rag_document import RagDocumentDTO
from src.repositories.postgres.rag_document import RagDocumentRepository


class RagDocumentModel:
    repo: RagDocumentRepository = RagDocumentRepository()

    async def exists(self, title: str, file_name: str, content_type: str) -> bool:
        """Check whether a document with the given file metadata exists.

        Args:
            title: Document title to match.
            file_name: File name to match.
            content_type: Content type to match.

        Returns:
            True if a matching document exists, otherwise False.
        """
        return await self.repo.exists(title, file_name, content_type)

    async def list(self, org_id: int) -> list[RagDocumentDTO]:
        """List documents belonging to an organization.

        Args:
            org_id: ID of the organization whose documents should be returned.

        Returns:
            The organization's documents.
        """
        return await self.repo.list(org_id)

    async def load(self, rag_doc_id: int) -> RagDocumentDTO | None:
        """Load a document by its ID.

        Args:
            rag_doc_id: ID of the document to load.

        Returns:
            The matching document, or None when it does not exist.
        """
        return await self.repo.load(rag_doc_id)

    async def load_content(self, rag_doc_id: int, org_id: int) -> bytes | None:
        """Load document content for the requested organization.

        Args:
            rag_doc_id: ID of the document whose content should be loaded.
            org_id: Organization that must own the document.

        Returns:
            The document content, or None when it does not exist.
        """
        return await self.repo.load_content(rag_doc_id, org_id)

    async def save(self, document: RagDocumentDTO) -> dict[str, object]:
        """Persist document metadata.

        Args:
            document: Document metadata to save.

        Returns:
            The saved document mapping, including its generated ID when inserted.
        """
        return await self.repo.save(document)

    async def save_content(self, rag_doc_id: int, org_id: int, content: bytes) -> bool:
        """Persist content for an existing document owned by an organization.

        Args:
            rag_doc_id: ID of the document to update.
            org_id: Organization that must own the document.
            content: Binary content to save.

        Returns:
            True when the content was saved, otherwise False.
        """
        return await self.repo.save_content(rag_doc_id, org_id, content)

    async def delete(self, rag_doc_id: int, org_id: int) -> bool:
        """Delete a document owned by an organization.

        Args:
            rag_doc_id: ID of the document to delete.
            org_id: Organization that must own the document.

        Returns:
            True when the document was deleted, otherwise False.
        """
        return await self.repo.delete(rag_doc_id, org_id)
