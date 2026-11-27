from tests.helpers.ai.providers.base import Provider, ProviderError


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, settings):
        super().__init__(settings)
        import anthropic

        self.sdk = anthropic
        self.client = anthropic.Anthropic(api_key=settings.api_key, max_retries=settings.retries)

    def decide(self, system, prompt, tool):
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.settings.max_tokens,
                system=system,
                tools=[{"name": tool["name"], "description": tool["description"], "input_schema": tool["schema"]}],
                tool_choice={"type": "tool", "name": tool["name"]},
                messages=[{"role": "user", "content": prompt}],
            )
        except self.sdk.APIError as error:
            raise ProviderError(str(error)) from error
        for block in response.content:
            if block.type == "tool_use":
                return dict(block.input)
        return {}