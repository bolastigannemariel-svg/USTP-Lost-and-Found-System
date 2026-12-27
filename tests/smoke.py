"""End-to-end test against a fresh test server. Do not use on your live database."""
import json, urllib.request, urllib.error, http.cookiejar, os, re
base=os.getenv("TEST_BASE","http://127.0.0.1:9876")
cred=os.getenv("TEST_CREDENTIALS","/tmp/lf-test-data/first-login.txt")
creds=dict(re.findall(r"ID=(\S+)\s+Password=(\S+)",open(cred).read()))
def client(): return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(c,a=None,code=200,**data):
    request=urllib.request.Request(base+("/api" if a else "/api/state"),data=json.dumps({"action":a,**data}).encode() if a else None,headers={"Content-Type":"application/json","X-LF-Request":"1"})
    try: response=c.open(request)
    except urllib.error.HTTPError as err: response=err
    result=json.loads(response.read()); assert response.code==code,(a,response.code,result); return result
admin,faculty,student=client(),client(),client()
for c,ident in [(admin,"admin"),(faculty,"faculty"),(student,"student")]: call(c,"login",identifier=ident,password=creds[ident])
call(student,"post",name="Blue umbrella",category="Others",status="Lost",location="Library",description="Blue folding umbrella",contact="Demo contact")
i=call(student)["items"][0]; assert i["approval"]=="Pending"
call(student,"review",403,id=i["id"],decision="Approved")
call(faculty,"review",id=i["id"],decision="Approved")
call(faculty,"report_found",id=i["id"],contact="Faculty office")
assert call(student)["items"][0]["status"]=="Found"
call(student,"claim",id=i["id"],date_found="2026-12-27",reason="Name tag inside")
c=call(admin)["claims"][0]
call(admin,"decide_claim",id=c["id"],decision="Approved")
assert call(student)["claims"][0]["status"]=="Approved"
call(faculty,"handover",id=c["id"],notes="Student identified item")
assert call(admin)["items"][0]["status"]=="Returned"
assert len(call(faculty)["handovers"])==1
call(admin,"add_user",identifier="S-100",email="demo100@example.invalid",name="Test Student",password="Testing-only-password",role="Student")
u=next(u for u in call(admin)["users"] if u["identifier"]=="S-100")
call(admin,"toggle_user",id=u["id"])
call(client(),"login",401,identifier="S-100",password="Testing-only-password")
assert call(student)["users"]==[] and call(student)["logs"]==[]
call(student,"logout"); call(student,None,401)
print("PASS: 3 roles, student post, staff review, found report, claim, owner verification, handover, account activation, access control and logout.")
