"""Ranking regressions use the real service, candidate retrieval and source grants."""
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from semantic_memory.assistant_context import AssistantEvidence
from semantic_memory.assistant_ranking import rank_evidence
from semantic_memory.service import MemoryService


class AssistantRankingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=MemoryService(Path(self.tmp.name)/'memory',focus_provider=lambda:None)
        self.addCleanup(self.s.close)
        self.projects=sorted(self.owner('enroll',ui_project_id=name)['project_id'] for name in ('one','two'))
    def owner(self,method,**params):return self.s.serve_request(self.s.owner_capability,method,params)
    def save(self,project,rid,text,title=''):
        return self.owner('save_excerpt',project_id=project,payload={
            'request_id':rid,'kind':'pasted_excerpt','text':text,'title':title})
    def search(self,question='SQLite backups',**kwargs):
        return self.owner('get_assistant_context',question=question,**kwargs)
    def seed_across_projects(self):
        self.save(self.projects[0],'storage','We chose SQLite because project data stays on this Mac.','Storage decision')
        self.save(self.projects[1],'backup','For SQLite backups we export a local snapshot every Friday.','Backup decision')
    def test_specific_backup_evidence_beats_first_project_at_limit_one(self):
        self.seed_across_projects()
        result=self.search(limit=1)
        self.assertEqual(result['evidence'][0]['title'],'Backup decision')
    def test_explicit_context_improves_generic_question_across_projects(self):
        self.seed_across_projects()
        result=self.search('Help me with this',current_text='SQLite backups',limit=1)
        self.assertEqual(result['evidence'][0]['title'],'Backup decision')
        self.assertFalse(result['current_context']['retained'])
    def test_preferred_project_does_not_override_stronger_relevance(self):
        self.seed_across_projects()
        result=self.search(preferred_project_id=self.projects[0],limit=1)
        self.assertEqual(result['evidence'][0]['title'],'Backup decision')
    def test_final_limit_does_not_hide_better_title_match_in_same_project(self):
        pid=self.projects[0]
        self.save(pid,'generic','SQLite '*30,'Storage')
        self.save(pid,'specific','SQLite is backed up every Friday.','SQLite backups')
        result=self.search(limit=1)
        self.assertEqual(result['evidence'][0]['title'],'SQLite backups')
    def test_revoked_high_relevance_source_is_never_ranked_or_returned(self):
        self.seed_across_projects();self.owner('revoke_project',project_id=self.projects[1])
        result=self.search(limit=1)
        self.assertEqual([e['title'] for e in result['evidence']],['Storage decision'])
    def test_unmatched_query_does_not_get_filled_with_recent_sources(self):
        self.seed_across_projects();result=self.search('quasarunicorn987654')
        self.assertEqual(result['status'],'no_history');self.assertEqual(result['evidence'],[])


class RankingSignalTests(unittest.TestCase):
    def evidence(self,citation,text,**kwargs):
        e=AssistantEvidence('p','chunk-'+citation,citation,text,'lmemm-note:test',
            '2026-11-16T10:00:00Z','pasted_excerpt',False,'',None)
        return replace(e,**kwargs)
    def first(self,query,*evidence,preferred=None):
        return rank_evidence(query,[(0,e) for e in evidence],preferred)[0][1].citation_id
    def test_repeated_single_term_cannot_outweigh_distinct_query_coverage(self):
        spam=self.evidence('spam','SQLite '*500)
        specific=self.evidence('specific','SQLite backups are local.')
        self.assertEqual(self.first('SQLite backups',spam,specific),'specific')
    def test_word_boundaries_do_not_treat_sql_as_sqlite(self):
        broad=self.evidence('broad','SQLite migration')
        exact=self.evidence('exact','SQL migration')
        self.assertEqual(self.first('SQL migration',broad,exact),'exact')
    def test_named_file_request_matches_only_safe_basename(self):
        named=self.evidence('named','Redwood notes',locator='/synthetic/redwood-plan.md')
        other=self.evidence('other','redwood plan md reference')
        self.assertEqual(self.first('redwood-plan.md',other,named),'named')
    def test_url_query_fragment_and_parent_folders_add_no_relevance(self):
        plain=self.evidence('a','SQLite',locator='https://example.org/source')
        dirty=self.evidence('z','SQLite',locator='https://example.org/source?backups=1#backups')
        parent=self.evidence('y','SQLite',locator='/synthetic/backups/source')
        self.assertEqual(self.first('SQLite backups',dirty,parent,plain),'a')
    def test_preference_breaks_equal_relevance_without_moving_weaker_source_up(self):
        a=self.evidence('a','SQLite',project_id='a')
        b=self.evidence('b','SQLite',project_id='b')
        self.assertEqual(self.first('SQLite',a,b,preferred='b'),'b')
    def test_equal_candidates_have_same_order_regardless_of_input_order(self):
        a=self.evidence('a','SQLite');b=self.evidence('b','SQLite')
        first=rank_evidence('SQLite',[(0,b),(0,a)])
        second=rank_evidence('SQLite',[(0,a),(0,b)])
        self.assertEqual(first,second)
    def test_older_specific_evidence_is_not_buried_by_a_recent_generic_match(self):
        old=self.evidence('old','SQLite backups',at='2020-01-01T00:00:00Z')
        recent=self.evidence('recent','SQLite',at='2026-11-16T00:00:00Z')
        self.assertEqual(self.first('SQLite backups',recent,old),'old')

if __name__=='__main__':unittest.main()
