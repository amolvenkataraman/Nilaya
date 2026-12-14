"""What apps build on: shared model bases (sdk.models) and the signals apps send each other (sdk.signals).

An app imports from here and from its own package, never another app's modules: another app's rows are reached by
UUID (`<thing>_ref` fields) and its features through the services it registers.
"""
