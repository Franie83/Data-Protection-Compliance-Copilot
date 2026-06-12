import os
import json
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from app.services.vector_store import VectorStoreManager

class GapAnalyzer:
    """Compares organizational documents against Nigerian frameworks to detect design gaps and priorities."""

    def __init__(self):
        self.vector_manager = VectorStoreManager()
        self._llm = None

    def _get_llm(self):
        """Lazily builds the OpenAI GPT-4o model instance with structured JSON configuration."""
        if not self._llm:
            api_key = os.environ.get('OPENAI_API_KEY')
            if not api_key or api_key == "sk-proj-..." or "MY_" in api_key:
                raise ValueError(
                    "Missing system credential: 'OPENAI_API_KEY' is either unconfigured or a placeholder in secrets. "
                    "Configure a valid OpenAI API key in your Secrets dashboard to activate comparative gap audits."
                )
            # Use JSON-mode to enforce strict schema-adherent responses
            self._llm = ChatOpenAI(
                openai_api_key=api_key,
                model="gpt-4o",
                temperature=0.1,
                model_kwargs={"response_format": {"type": "json_object"}}
            )
        return self._llm

    def analyze_document_gaps(self, org_text, framework):
        """Compares raw organizational text against official statutory regulations."""
        if not org_text:
            return {
                "overall_score": 0,
                "findings": []
            }

        # Step 1: Query the vector manager for key checkpoints/clauses of the selected regulation framework
        reg_chunks = []
        try:
            # Retrieve relevant checkpoints from legal frameworks
            reg_matches = self.vector_manager.similarity_search(
                query="Identify core requirements, consent protocols, controller obligations, data subject rights, and security policies",
                filetype='regulation',
                framework=framework,
                top_k=8
            )
            reg_chunks = [match["text"] for match in reg_matches]
        except Exception as e:
            print(f"[GapAnalyzer] Error retrieving regulatory reference context: {str(e)}")

        # Fallback raw legal definitions if index is temporarily empty
        if not reg_chunks:
            reg_chunks = [
                "Edo State Digital Policy requires strict local storage of state citizen registries, public metadata safeguards, and security clearance for standard files transfers.",
                "Nigeria Data Protection Act (NDPA) 2023 requires explicit lawful bases for processing personal data, appointment of a Data Protection Officer (DPO), and registered data impact assessments (DPIAs).",
                "Nigeria Data Protection Regulation (NDPR) 2019 requires annual audits submitted to NITDA/NDPB, detailed public privacy policy notices, and strict data security protocols."
            ]

        regulations_context = "\n\n".join(reg_chunks)
        
        # Step 2: Formulate the structured Comparison System prompt
        system_instruction = (
            "You are a Senior Data Privacy Auditor specializing in Nigerian Compliance Operations.\n\n"
            "Your task is to analyze the Organization's Policy against target Legal Framework specifications and identify missing items or compliance gaps.\n"
            "You MUST output your assessment strictly as a JSON object of the following exact format:\n"
            "{\n"
            "  \"overall_score\": 75,\n"
            "  \"findings\": [\n"
            "    {\n"
            "      \"gap\": \"Detailed description of the compliance gap noticed\",\n"
            "      \"requirement\": \"The official legal rule or clause that is violated/missing based on regulations\",\n"
            "      \"current_state\": \"How the organization's current policy fares on this item\",\n"
            "      \"missing\": \"What specific controls or wording are missing from the policy\",\n"
            "      \"action\": \"Actionable steps the organization must take to resolve the compliance gap\",\n"
            "      \"priority\": \"Critical\" // Must be exactly: Critical, High, Medium, or Low\n"
            "    }\n"
            "  ]\n"
            "}\n\n"
            "Guidelines:\n"
            "- 'overall_score' must reflect your holistic percentage estimate (0-100) of how compliant their current text is.\n"
            "- Compare the texts rigorously, looking for specific areas such as Consent, Security Measures, Subject Rights, Auditing, and DPO appointments.\n"
            "- Keep findings highly descriptive and fully fleshed out with practical Nigerian compliance guidance."
        )

        user_content = (
            f"=== TARGET NIGERIAN REGULATION GUIDELINES ({framework}) ===\n"
            f"{regulations_context}\n\n"
            f"=== ORGANIZATIONAL POLICY UNDER REVIEW ===\n"
            f"{org_text[:12000]}\n\n"  # Cap text safely to fit prompt context limits
            f"Perform comparative compliance analysis and return results in the requested JSON scheme format:"
        )

        # Step 3: Run Open AI completion request
        try:
            llm = self._get_llm()
            messages = [
                SystemMessage(content=system_instruction),
                HumanMessage(content=user_content)
            ]
            response = llm.invoke(messages)
            raw_text = response.content
            
            # Parse results and safety evaluate
            parsed_report = json.loads(raw_text)
            overall_score = parsed_report.get("overall_score", 50)
            findings = parsed_report.get("findings", [])
            
            return {
                "overall_score": overall_score,
                "findings": findings
            }
            
        except Exception as err:
            print(f"[GapAnalyzer] Structured OpenAI evaluation error: {str(err)}")
            # Custom fallback report indicating analysis status failures
            return {
                "overall_score": 0,
                "findings": [
                    {
                        "gap": "Analysis Interrupted",
                        "requirement": "The analysis service encountered an environment error.",
                        "current_state": "Unable to verify policy against official rules.",
                        "missing": "API configuration credentials.",
                        "action": f"Please verify your OPENAI_API_KEY. Error context: {str(err)}",
                        "priority": "Critical"
                    }
                ]
            }
