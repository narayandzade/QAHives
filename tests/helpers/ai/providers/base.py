from abc import ABC, abstractmethod


class ProviderError(Exception):
    pass


class Provider(ABC):
    name = ""

    def __init__(self, settings):
        self.settings = settings
        self.model = settings.model

    @abstractmethod
    def decide(self, system, prompt, tool):
        raise NotImplementedError