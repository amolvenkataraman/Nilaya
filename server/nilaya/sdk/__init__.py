"""What apps build on: shared model bases (sdk.models), the signals apps send each other (sdk.signals), the context
an app's register(ctx) is given (sdk.context) and the services apps offer each other (sdk.services).

An app imports from here and from its own package, never another app's modules: another app's rows are reached by
UUID (`<thing>_ref` fields) and its features through the services it registers. Only an integration module (loaded
with ctx.when while the integration is on) may import the apps its integration requires.
"""
