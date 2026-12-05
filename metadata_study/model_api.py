# Name of the output-token limit parameter each provider's API expects.
TOKEN_LIMIT_PARAM = {
    "openai": "max_completion_tokens",
    "anthropic": "max_tokens",
    "google": "max_output_tokens",
    "gemini": "max_output_tokens",
    "ollama": "num_predict",
}


class ModelAPI:
    def __init__(self, model_name: str, provider: str, max_tokens: int = 4096):
        self.model_name = model_name
        self.provider = provider.strip().lower()
        self.max_tokens = max_tokens
        if self.provider == "openai":
            from openai import OpenAI

            self.client = OpenAI()
        if self.provider == "anthropic":
            from anthropic import Anthropic

            self.client = Anthropic()
        if self.provider in ("google", "gemini"):
            from google import genai

            self.client = genai.Client()
        if self.provider == "ollama":
            import ollama

            self.client = ollama.Client()
        elif self.provider not in ("openai", "anthropic", "google", "gemini"):
            raise ValueError("provider must be OpenAI, Anthropic, Google/Gemini, or Ollama")

    def token_limit(self) -> dict:
        """Return the output-token limit keyed by the parameter name this provider expects."""
        return {TOKEN_LIMIT_PARAM[self.provider]: self.max_tokens}

    def run(self, system_prompt: str, user_prompt: str) -> str:
        if self.provider == "openai":
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                **self.token_limit(),
            )
            return response.choices[0].message.content
        if self.provider == "anthropic":
            response = self.client.messages.create(
                model=self.model_name,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                **self.token_limit(),
            )
            if response.stop_reason == "refusal":
                category = response.stop_details.category if response.stop_details else None
                raise RuntimeError(f"Model refused the request (category: {category})")
            # The response can also hold thinking blocks; keep only the text.
            return "".join(block.text for block in response.content if block.type == "text")
        if self.provider in ("google", "gemini"):
            response = self.client.generate_text(
                model=self.model_name,
                prompt=f"{system_prompt}\n\n{user_prompt}",
                **self.token_limit(),
            )
            return response.text
        if self.provider == "ollama":
            response = self.client.generate(
                model=self.model_name,
                system=system_prompt,
                prompt=user_prompt,
                options=self.token_limit(),
            )
            return response.response
        raise ValueError("provider must be OpenAI, Anthropic, Google/Gemini, or Ollama")