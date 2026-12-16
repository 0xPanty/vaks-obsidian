"""Optional query expansion. Only original note lines can become evidence."""
from __future__ import annotations
from collections import OrderedDict
from dataclasses import replace
from time import perf_counter
import re
from .common import digest,IntegrityError
from .matching import english_terms,eligible


class LocalTerms:
    """Avoid writing search strings into the corpus or the index."""
    def __init__(self,factory=None):
        self.factory=factory
        self.instance=None
        self.cache=OrderedDict()

    def prepare(self,req,method):
        meta=dict(source="manual" if req.terms.strip() else "off",terms=req.terms,
                  elapsed_ms=0.,cached=False,attempted=False)
        if req.terms.strip() or not (method=="vaks" and eligible(req.question)
                or method=="bilingual" and re.search(r"[\u3400-\u9fff]",req.question)):
            return req,meta
        t=perf_counter()
        meta["attempted"]=True
        try:
            key=digest(req.question)
            if key in self.cache:
                self.cache.move_to_end(key)
                meta["cached"]=True
                words=self.cache[key]
            else:
                if self.instance is None:
                    from .translate import Translator
                    self.instance=(self.factory or Translator)()
                words=english_terms(self.instance.translate(req.question))
                self.cache[key]=words
                while len(self.cache)>96:
                    self.cache.popitem(last=False)
            meta.update(source="local" if words else "empty",terms=words)
            return replace(req,automatic_terms=words),meta
        except (ImportError,OSError,RuntimeError,IntegrityError,LookupError,ValueError):
            meta.update(source="failed")
            return req,meta
        finally:
            meta["elapsed_ms"]=round((perf_counter()-t)*1000,3)

