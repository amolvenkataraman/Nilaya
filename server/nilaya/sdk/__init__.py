# SPDX-License-Identifier: MIT
"""What apps build on, and all an installed app may import from Nilaya (docs/APPS.md):

    nilaya.sdk.ids        uuid7(): a time-ordered UUID, for a row's id
    nilaya.sdk.models     model bases: uuid_pk() (a time-ordered UUID primary key), Owned (a row of one person's:
                          id and owner), Member (someone's access to a shared thing)
    nilaya.sdk.text       plain(text, limit): typed text as stored; html_to_text(html): HTML from outside as text
    nilaya.sdk.signals    the signals apps send each other (a place deleted, contacts merged)
    nilaya.sdk.context    the context an app's register(ctx) is given
    nilaya.sdk.services   services.get(name): what another app offers, or None while it's off

An app imports from here and from its own package, never another app's modules: another app's rows are reached by
UUID (`<thing>_ref` fields) and its features through the services it registers. Only an integration module (loaded
with ctx.when while the integration is on) may import the apps its integration requires. Its API is mounted under
the platform's, which signs people in (a session, or an API key with the app's scope) before a view runs:
request.user is who's asking.
"""
