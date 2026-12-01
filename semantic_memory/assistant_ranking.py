"""Local lexical ordering of already-authorized candidates, never a confidence score.

This cannot retrieve missing candidates or establish the truth of a source.
Only exact chunk text and retained metadata are read; originals are not opened.
"""
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit,unquote

METHOD='local-lexical-chain-v2'


def _words(text):
    return tuple(re.findall(r'\w+',text.casefold(),flags=re.UNICODE))


def _basename(locator):
    if not locator or locator.startswith('trace-'):return ''
    try:
        path=urlsplit(locator).path if '://' in locator else locator
        return PurePosixPath(unquote(path)).name
    except ValueError:return ''


def rank_evidence(query,candidates,preferred_project_id=None):
    """Sort (project-local rank, immutable evidence) using shared query signals.

    Exact source names lead, then distinct term/phrase coverage. Repetition adds
    no weight. Preference/local ranks break relevance ties; IDs make them stable.
    The caller must authorize candidates before this function and fence output.
    """
    words=_words(query);wanted=frozenset(words)
    def key(candidate):
        local_rank,e=candidate
        body=_words(e.text);title=_words(e.title);name=_words(_basename(e.locator))
        body_set=frozenset(body);title_set=frozenset(title);name_set=frozenset(name)
        exact=bool(words and (words==title or words==name))
        chain=getattr(e,'memory_chain',None)
        chain_set=frozenset(_words(chain.moment_text+' '+(chain.purpose or '')+' '+chain.project_name)) if chain else frozenset()
        # Token boundaries prevent 'sql' matching 'SQLite' or path query strings.
        phrase=bool(words and (' '+ ' '.join(words)+' ') in (' '+' '.join(body)+' '))
        return (-int(exact),-len(wanted&(body_set|title_set|name_set|chain_set)),
                -len(wanted&chain_set),
                -len(wanted&body_set),-int(phrase),-len(wanted&title_set),
                e.project_id!=preferred_project_id,local_rank,
                e.project_id,e.citation_id,e.chunk_id)
    return tuple(sorted(candidates,key=key))
