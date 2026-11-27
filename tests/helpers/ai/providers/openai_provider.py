import json

from tests.helpers.ai.providers.base import Provider, ProviderError


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, settings):
        super().__init__(settings)
        import openai

        self.sdk = openai
        self.client = openai.OpenAI(api_key=settings.api_key, max_retries=settings.retries)

    def decide(self, system, prompt, tool):
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                max_completion_tokens=self.settings.max_tokens,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                tools=[
                    {
                        "type": "function",
                        "function": {
                            "name": tool["name"],
                            "description": tool["description"],
                            "parameters": tool["schema"],
                        },
                    }
                ],
                tool_choice={"type": "function", "function": {"name": tool["name"]}},
            )
        except self.sdk.OpenAIError as error:
            raise ProviderError(str(error)) from error
        message = response.choices[0].message
        for call in message.tool_calls or []:
            try:
                data = json.loads(call.function.arguments or "{}")
            except ValueError:
                continue
            if isinstance(data, dict):
                return data
        return {}