from typing import Literal
import sqlite3
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from gateway.api.deps import get_services
from gateway.security import Principal, get_principal, get_identity, require_tenant_role
from gateway.services import Services
from gateway import operations as op

router=APIRouter(tags=['Organization operations'])
Kind=Literal['workspace','programme','indicator','donor','workflow']
class RecordIn(BaseModel):
    name:str=Field(min_length=1,max_length=120)
    data:dict=Field(default_factory=dict)
class OrganizationIn(BaseModel):
    name:str=Field(min_length=1,max_length=120)
    slug:str=Field(min_length=3,max_length=60,pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')

@router.post('/organizations',status_code=201)
def organization(body:OrganizationIn, username:str=Depends(get_identity), s:Services=Depends(get_services)):
    try:
        row=s.db.create_tenant(body.name,body.slug,username)
    except sqlite3.IntegrityError:
        raise HTTPException(409,'organization slug unavailable') from None
    return row

@router.get('/operations/{kind}')
def records(kind:Kind,p:Principal=Depends(get_principal),s:Services=Depends(get_services)):
    return {'records':op.list_records(s.db,p.tenant_id,kind)}

@router.post('/operations/{kind}',status_code=201)
def create(kind:Kind,body:RecordIn,p:Principal=Depends(require_tenant_role('owner','admin')),s:Services=Depends(get_services)):
    try:
        rid=op.create(s.db,p.tenant_id,p.username,kind,body.name,body.data)
    except ValueError as e:
        raise HTTPException(422,str(e)) from None
    s.db.audit(p.username,'operations.create',{'kind':kind,'id':rid},p.tenant_id)
    return {'id':rid}

@router.post('/workflows/{workflow_id}/run')
def run(workflow_id:str,p:Principal=Depends(require_tenant_role('owner','admin','analyst')),s:Services=Depends(get_services)):
    try:
        result=op.run_workflow(s.db,p.tenant_id,p.username,workflow_id)
    except KeyError:
        raise HTTPException(404,'workflow not found') from None
    s.db.audit(p.username,'workflow.run',{'id':result['id']},p.tenant_id)
    return result

@router.get('/organization/audit')
def audit(p:Principal=Depends(require_tenant_role('owner','admin')),s:Services=Depends(get_services)):
    return {'events':s.db.recent_audit(100,p.tenant_id)}
