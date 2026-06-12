import os
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from app.services.vector_store import VectorStoreManager

class RAGEngine:
    """Combines semantic vector search matched with GPT-4o queries to synthesize cited answers."""

    def __init__(self):
        self.vector_manager = VectorStoreManager()
        self._llm = None

    def _get_llm(self):
        """Lazily builds the OpenAI GPT-4o model with configurations."""
        if not self._llm:
            api_key = os.environ.get('OPENAI_API_KEY')
            if not api_key or api_key == "sk-proj-..." or "MY_" in api_key:
                raise ValueError(
                    "Missing system credential: 'OPENAI_API_KEY' is either unconfigured or a placeholder in the secrets dashboard. "
                    "Please configure a valid API key from OpenAI inside your Settings/Secrets tab to proceed with GPT-4o queries."
                )
            self._llm = ChatOpenAI(
                openai_api_key=api_key,
                model="gpt-4o",
                temperature=0.1  # Low temperature for strict regulatory precision
            )
        return self._llm

    def answer_compliance_query(self, query, framework=None, history=None):
        """Answers organizational questions citing specific clauses from regulations."""
        if not history:
            history = []

        # Step 1: Retrieve context fragments matching both the framework and global regulations
        # Search over official regulations ('regulation')
        reg_results = []
        try:
            reg_results = self.vector_manager.similarity_search(
                query=query,
                filetype='regulation',
                framework=framework,
                top_k=4
            )
        except Exception as ex:
            print(f"[RAGEngine] Similarity search fallback warning: {str(ex)}")

        # Step 2: Combine matched texts into a cohesive reference context block
        context_blocks = []
        citations_list = []
        
        for idx, result in enumerate(reg_results):
            text_fragment = result["text"]
            meta = result["metadata"]
            filename = meta.get("filename", "Official Regulation Document")
            chunk_idx = meta.get("chunk_index", 0)
            
            ref_id = f"REF-{idx + 1}"
            context_blocks.append(f"[{ref_id}] Source: {filename} (Segment #{chunk_idx + 1})\nContent: {text_fragment}")
            
            citations_list.append({
                "ref_id": ref_id,
                "source": filename,
                "segment": chunk_idx + 1,
                "text_snippet": text_fragment[:160] + "..." if len(text_fragment) > 160 else text_fragment
            })

        context_string = "\n\n".join(context_blocks)
        if not context_string:
            context_string = "No relevant official data protection clauses found in index. Rely on internal guidelines."

        # Step 3: Build the system safety guideline and system prompts
        system_instruction = (
            "You are the 'Edo Compliance Copilot' legal counselor, an expert in Nigerian data protection laws "
            "(NDPA 2023, NDPR 2019, and the Edo State Digital Policy).\n\n"
            "Your objective is to answer organizational compliance inquiries with absolute precision and professional rigor. "
            "Please follow these instructions closely:\n"
            "1. Ground your responses strictly in the provided Context. Do not invent regulations or make assumptions.\n"
            "2. Whenever you quote or refer to a regulation, refer to it using its designated index citation (e.g. [REF-1], [REF-2]).\n"
            "3. If the answer cannot be confidently deduced from the provided context, state clearly: "
            "'I cannot find a direct answer in the legal reference archives for this question, but based on general frameworks...', "
            "and then provide cautious guidance.\n"
            "4. Keep your language highly professional, clean, objective, and authoritative."
        )

        # Assemble human conversation thread inclusive of historical context
        conversation_messages = [
            SystemMessage(content=system_instruction)
        ]

        # Add brief history entries is applicable
        for sent, resp in history[-3:]: # Cap history at last 3 turns
            conversation_messages.append(HumanMessage(content=sent))
            conversation_messages.append(HumanMessage(content=f"Assistant: {resp}"))

        user_prompt = (
            f"Regulatory context available:\n{context_string}\n\n"
            f"User Inquiry: {query}\n\n"
            f"Expert cited response:"
        )
        conversation_messages.append(HumanMessage(content=user_prompt))

        # Step 4: Call OpenAI GPT-4o client
        try:
            llm = self._get_llm()
            ai_message = llm.invoke(conversation_messages)
            ai_text = ai_message.content
            
            return {
                "answer": ai_text,
                "citations": citations_list
            }
        except Exception as core_error:
            # Handle key deficiencies or transient network failures gracefully
            error_msg = str(core_error)
            print(f"[RAGEngine] Generation failure: {error_msg}")
            return {
                "answer": f"Retrieval Error: {error_msg}\n\nPlease check your OpenAI key connection setup.",
                "citations": []
            }
