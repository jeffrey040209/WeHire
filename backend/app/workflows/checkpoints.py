"""LangGraph saver using the caller's transaction and locked recruitment run.

Only code-owned reference state is serialised. No pickle, credentials, prompts or model
responses. Checkpoints and stage dispatch commit/rollback together, including pending writes.
"""
import base64
from types import SimpleNamespace
from threading import RLock
from sqlalchemy import select
from langgraph.checkpoint.base import BaseCheckpointSaver,CheckpointTuple
from app.models.pipeline import GraphCheckpoint

class TransactionalSaver(BaseCheckpointSaver):
    def __init__(self,db,run_id):
        super().__init__();self.db=db;self.run_id=run_id;self.lock=RLock()
        records=list(db.scalars(select(GraphCheckpoint).where(GraphCheckpoint.run_id==run_id).order_by(GraphCheckpoint.id)))
        self.rows={r.checkpoint_id:SimpleNamespace(checkpoint_id=r.checkpoint_id,parent_id=r.parent_id,data=dict(r.data)) for r in records}
        self.changed=set()

    def encode(self,value):
        kind,data=self.serde.dumps_typed(value)
        return [kind,base64.b64encode(data).decode('ascii')]

    def decode(self,value):
        return self.serde.loads_typed((value[0],base64.b64decode(value[1])))

    def row(self,config):
        identifier=config['configurable'].get('checkpoint_id')
        return self.rows.get(identifier) if identifier else next(reversed(self.rows.values()),None)

    def get_tuple(self,config):
        row=self.row(config)
        if row is None:return None
        cfg={'configurable':{'thread_id':str(self.run_id),'checkpoint_ns':'','checkpoint_id':row.checkpoint_id}}
        parent={'configurable':{**cfg['configurable'],'checkpoint_id':row.parent_id}} if row.parent_id else None
        return CheckpointTuple(cfg,self.decode(row.data['checkpoint']),self.decode(row.data['metadata']),parent,
            self.decode(row.data['writes']))

    def put(self,config,checkpoint,metadata,new_versions):
        row=SimpleNamespace(checkpoint_id=checkpoint['id'],
            parent_id=config['configurable'].get('checkpoint_id'),data={'checkpoint':self.encode(checkpoint),
            'metadata':self.encode(metadata),'writes':self.encode([])})
        self.rows[row.checkpoint_id]=row;self.changed.add(row.checkpoint_id)
        return {'configurable':{'thread_id':str(self.run_id),'checkpoint_ns':'','checkpoint_id':checkpoint['id']}}

    def put_writes(self,config,writes,task_id,task_path=''):
        row=self.row(config)
        if row is None:raise ValueError('Missing checkpoint')
        previous=self.decode(row.data['writes'])
        previous=[entry for entry in previous if entry[0]!=task_id]
        previous.extend((task_id,key,value) for key,value in writes)
        row.data={**row.data,'writes':self.encode(previous)}
        self.changed.add(row.checkpoint_id)

    def flush(self):
        # LangGraph uses a checkpoint executor. It only writes in-memory here;
        # the invoking thread persists all checkpoints in its domain transaction.
        for identifier,row in self.rows.items():
            if identifier not in self.changed:continue
            existing=self.db.scalar(select(GraphCheckpoint).where(GraphCheckpoint.run_id==self.run_id,GraphCheckpoint.checkpoint_id==identifier))
            if existing:existing.data=row.data
            else:self.db.add(GraphCheckpoint(run_id=self.run_id,checkpoint_id=identifier,parent_id=row.parent_id,data=row.data))
        self.db.flush()
