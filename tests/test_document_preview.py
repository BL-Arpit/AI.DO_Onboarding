"""Check HR preview access and raster conversion on disposable records."""
import io
from PIL import Image
from aido.storage.database import files, sha
from main import app
from aido.storage.repository import Repository
from test_api import client, login  # noqa: F401


def test_document_preview(client):
    db = app.state.db
    url = "/api/hr/documents"
    with db.engine.begin() as c:
        repo = Repository(db,c,dict(id="0",role="hr_admin",tenant="t"))
        repo.save(dict(entity="employees",id="person",name="Sample",email="person@example.org",
                       phone="1234567890",owner="1",status="draft",version=0))
        for kind in ("PDF","PNG"):
            buf=io.BytesIO()
            image=Image.new("RGB",(120,80),"white")
            image.save(buf,kind,**({"save_all":True,"append_images":[image]} if kind=="PDF" else {}))
            data=buf.getvalue()
            c.execute(files.insert().values(id=kind,tenant="t",actor="1",created=1,
                mime="application/pdf" if kind=="PDF" else "image/png",
                filename="example",content=data,text="example",digest=sha(data)))
            repo.save(dict(entity="evidence",id="e"+kind,owner="1",version=0,usable=True,
                           employee_id="person",blob_id=kind,kind="PAN_CARD",sha=sha(data)))
    assert client.get(url).json()==[]
    assert client.get(url+"/ePDF").status_code==404
    with db.engine.begin() as c:
        c.execute(db.employees.update().where(db.employees.c.id=="person").values(status="submitted"))
    assert len(client.get(url).json())==2
    assert client.get("/api/files/PDF").status_code==403
    assert client.get(url+"/ePNG").content.startswith(b"\xff\xd8")
    login(client,"hr_approver")
    page=client.get(url+"/ePDF?page=2")
    assert page.status_code==200,page.text[:100]
    assert page.headers["x-page-count"]=="2" and "no-store" in page.headers["cache-control"]
    assert client.get(url+"/ePDF?page=3").status_code==404
    with db.engine.begin() as c:
        c.execute(files.update().where(files.c.id=="PDF").values(tenant="other"))
    assert client.get(url+"/ePDF").status_code==404
    login(client,"employee")
    assert client.get(url).status_code==403
    assert client.get(url+"/ePNG").status_code==403
