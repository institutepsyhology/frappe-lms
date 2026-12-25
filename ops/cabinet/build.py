"""Adapt the exact LMS 2.64 runtime. Read base files from the previous read-only mounts."""
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ENTRY = "school-index-08c31650f1d8a09b.js"
STATS = "Statistics-BH5mpyUl.js"
COURSES = "Courses-DS7cZz6i.js"
LIST = "ListPage.vue_vue_type_script_setup_true_lang-DjWOrmci.js"
HTML = "_lms.html"
POLICY = "cabinet_statistics.py"
SCRIPTS = "cabinet_scripts.py"
FOOTER = "cabinet_footer.py"
SITES = ("my-lk.mastervision.su", "my-lk.iomp.ru", "my-lk.mv-centr.ru")
PINS = {
    ENTRY: "08c31650f1d8a09be0b39dfb4d0ee83d7163e035816daf5434e2427513a54bdc",
    STATS: "33c704abb688b57edac1786510831b901e3aca5ddd50bd8a8319f8a153d88da5",
    COURSES: "bd709ea921b8a1665b27f4417613114358aebfd5d6a6c83b6712f3f5ba78f7f2",
    LIST: "b7ca144ac4f0a45f94ae7b355f9d373eadc7df77a627c875129666fc8a7b1881",
    HTML: "028b09625a7b2963e39a9bb34bd7c42c8d60e8dfd55d5808862f586f7af524de",
    "api.py": "697e15ab6f95968d9aad6bf5f039393f5c16fbb19857f782408a8e6f2421d8c2",
    "utils.py": "e6d5057fdfb0c2520e1aeb1a58105dadb5b38aee4b2d696d49eecd0e1d948257",
}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def swap(text, old, new, count=1):
    require(text.count(old) == count, "Unexpected source at " + old[:72])
    return text.replace(old, new)


def before_body(text, name, lines):
    match = list(re.finditer(r"^def " + name + r"\([^)]*\)(?: -> [^:\n]+)?:\n", text, re.M))
    require(len(match) == 1, "Signature changed for " + name)
    at = match[0].end()
    if text.startswith('\t"""', at):
        at = text.index('"""\n', at + 4) + 4
    return text[:at] + "".join("\t" + line + "\n" for line in lines) + text[at:]


def backend(api, utils):
    guard = ["from lms.lms.cabinet_statistics import require_general", "require_general()"]
    api = before_body(api, "get_chart_details", guard)
    for method in ("get_chart_data", "get_course_completion_data"):
        utils = before_body(utils, method, guard)
    # Previously opened tabs must also stop offering job postings.
    for method, empty in (("get_job_opportunities", "[]"), ("get_job_opportunities_count", "0")):
        api = before_body(api, method, [
            "from lms.lms.cabinet_statistics import scoped",
            "if scoped():",
            "\treturn " + empty,
        ])
    def restrict_batches(source, method, empty):
        return before_body(source, method, [
            "from lms.lms.cabinet_statistics import show_batches",
            "if not show_batches():",
            "\treturn " + empty,
        ])

    for method in ("get_my_batches", "get_created_batches"):
        api = restrict_batches(api, method, "[]")
    for method, empty in (("get_batches", "[]"), ("get_batch_count", "0"),
                          ("get_batch_details", "{}"), ("get_batch_courses", "[]")):
        utils = restrict_batches(utils, method, empty)
    api = swap(api, "\tuser.sitename = frappe.local.site\n", """\tuser.sitename = frappe.local.site
\tfrom lms.lms.cabinet_statistics import scoped, sections
\tif scoped():
\t\tuser.cabinet_sections = sections()
""")
    api = swap(api, "\treturn sidebar_items\n", """\tfrom lms.lms.cabinet_statistics import scoped, sections
\tif scoped():
\t\tvisible = sections()
\t\tsidebar_items.jobs = 0
\t\tfor key in ("statistics", "batches"):
\t\t\tif not visible[key]:
\t\t\t\tsidebar_items[key] = 0
\treturn sidebar_items
""")
    return api, utils


def entry(source, statistics):
    # Desktop, guest mobile tabs, settings and keyboard search. Without a resolver the
    # palette discards historical job results and their empty group.
    jobs = '{label:"Jobs",icon:"Briefcase",to:"Jobs",activeFor:["Jobs","JobDetail"]},'
    stats = '{label:"Statistics",icon:"TrendingUp",to:"Statistics",activeFor:["Statistics"]}'
    source = swap(source, jobs, "", 2)
    source = swap(source, stats + ',{label:"Log in"', '{label:"Log in"')
    source = swap(source, stats, stats[:-1] + ',condition:()=>cabinetVisible(e.data,"statistics")}')
    source = navigation(source)
    for field in (
        '{label:"Jobs",name:"jobs",type:"checkbox",description:"Show the Jobs link in the sidebar."},',
        '{id:"jobs",label:"Jobs",icon:"lucide-briefcase",listRoute:"Jobs"},',
        '"Job Opportunity":t=>({name:"JobDetail",params:{job:t}}),',
    ):
        source = swap(source, field, "")
    source = swap(source, 'DISCOVER:["Jobs","Statistics"]', 'DISCOVER:["Statistics"]')
    start = source.index('{label:"Jobs",columns:')
    end = source.index('{label:"Integrations",columns:', start)
    require(end - start < 300 and "allow_job_posting" in source[start:end], "Unexpected job settings")
    source = swap(source, source[start:end], "")
    # Keep route names for existing bookmarks, with no job components or forms mounted.
    for name in ("Jobs", "JobDetail", "JobApplications", "JobForm"):
        anchor = 'name:"' + name + '",'
        start = source.index(anchor) + len(anchor)
        end = source.index('},{path:', start)
        require(source[start:end].startswith('component:()=>ht(()=>import("./' + name + '-')
                and end - start < 180, "Unexpected job route")
        source = swap(source, source[start:end], 'redirect:{name:"Courses"}')
    source = swap(source, 'name:"Statistics",component:', 'name:"Statistics",meta:{requiresAuth:!0},component:')
    source = swap(source, '"Lesson","SCORMChapter"])', '"Lesson","SCORMChapter","Statistics"])')
    source = swap(source, STATS, statistics, 2)
    require('label:"Jobs"' not in source and '"Job Opportunity"' not in source and
            'import("./Job' not in source and 'allow_job_posting' not in source, "Remaining jobs entry")
    return source


def navigation(source):
    # A guest phone has its own static tab list. Signed-in phones and the
    # desktop use the same conditions and must also respond to persona changes.
    source = swap(source, '{label:"Batches",icon:"Users",to:"Batches",activeFor:["Batches","BatchDetail"]},', '')
    link = '{label:"Batches",icon:"Users",to:"Batches",activeFor:["Batches","BatchDetail","Batch","BatchForm"]}'
    source = swap(source, link, link[:-1] + ',condition:()=>cabinetVisible(e.data,"batches")}')
    source = swap(source, '"LMS Batch":t=>({name:"BatchDetail",params:{batchName:t}})',
                  '"LMS Batch":t=>cabinetVisible(qa().userResource.data,"batches")?'
                  '({name:"BatchDetail",params:{batchName:t}}):null')
    source = swap(source, 'cache:"Sidebar Settings",', '')
    source = swap(source, 'Oe(m.settings,()=>{W()}),',
                  'Oe(m.settings,()=>{W()}),Oe(()=>b.currentRoute.value.query.personalLearning,()=>W()),')
    source = swap(source, 'Oe(()=>r.data,d,{deep:!0})',
                  'Oe(()=>o.currentRoute.value.query.personalLearning,d),Oe(()=>r.data,d,{deep:!0})')
    source = swap(source, 't.isEvaluator,t.hasUserInfo].map(',
                  't.isEvaluator,t.hasUserInfo,cabinetVisible(qa().userResource.data,"batches"),'
                  'cabinetVisible(qa().userResource.data,"statistics")].map(')
    guard = 'try{o&&await r.promise}catch{o=!1}'
    source = swap(source, guard, guard + 'const deniedPage=cabinetRedirect(t,o?r.data:null);'
                  'if(deniedPage)return n(deniedPage);')
    helpers = (HERE / "navigation.mjs").read_text(encoding="utf8").replace("export function ", "function ")
    return source + "\n" + helpers


def dashboard(source):
    for name in ("statistics", "enrollments", "certifications", "courseCompletion"):
        source = swap(source, 'cache:["' + name + '"],', '') if name != "courseCompletion" else swap(
            source, ',cache:["courseCompletion"]', '')
    source = swap(source, "export{O as default};", "const SchoolDashboard = O;")
    styles = json.dumps((HERE / "statistics.css").read_text(encoding="utf8"), ensure_ascii=False)
    return source + "\nconst cabinetStyles = " + styles + ";\n" + (HERE / "statistics.mjs").read_text(encoding="utf8")


def catalogue(files, text, main):
    # Only Courses imports this ListPage variant. Insert one slot just below
    # the sticky header, keeping the normal filters, card grid and footer.
    boundary = 'w(G,{title:t.title,selecting:C.value}'
    layout = swap(text[LIST], boundary, 'd(e.$slots,"beforeBody"),' + boundary).encode()
    layout_name = "cabinet-course-list-" + digest(layout)[:16] + ".js"
    files[layout_name] = layout
    page = swap(text[COURSES], LIST, layout_name)
    actions = 'actions:c(()=>[o.value!=="enrolled"'
    page = swap(page, actions, 'beforeBody:c(()=>[p(CatalogueLogin)]),'
                'actions:c(()=>[p(CatalogueLogin,{compact:true}),o.value!=="enrolled"')
    ui = (HERE / "guest_login.mjs").read_text(encoding="utf8")
    page += '\nimport {cI as loginNode, ei as loginUsers} from "./index-CJqLr70B.js";\n'
    page += ui.replace("export function ", "function ")
    page += "\nconst CatalogueLogin = createCatalogueLogin(loginNode, W, loginUsers, se);\n"
    data = page.encode()
    name = "cabinet-courses-" + digest(data)[:16] + ".js"
    files[name] = data
    # Dependency 14 is the stock shared ListPage. Replace its preload only on
    # this route. Other pages still use the upstream file.
    main = swap(main, COURSES, name, 2)
    return swap(main, '__vite__mapDeps([12,13,14,15,16,17,18,19,1,2,3,4,5])',
                '__vite__mapDeps([12,13,15,16,17,18,19,1,2,3,4,5]).concat("assets/' + layout_name + '")')


def editor_asset(files, section, extra=""):
    ui = (HERE / (section + "_editor.mjs")).read_text(encoding="utf8") + "\n" + extra
    ui += "\n" + (HERE / "scripts_api.mjs").read_text(encoding="utf8")
    styles = json.dumps((HERE / (section + "_editor.css")).read_text(encoding="utf8"), ensure_ascii=False)
    ui += '\nconst editorStyle = document.createElement("style");\neditorStyle.textContent = ' + styles
    ui += ';\ndocument.head.appendChild(editorStyle);\n'
    data = ui.encode()
    name = "cabinet-" + section + "-" + digest(data)[:16] + ".js"
    files[name] = data
    return name


def appearance(files, main):
    # Settings pages remain usable even if a published widget or footer breaks.
    view = (HERE / "footer_view.mjs").read_text(encoding="utf8").encode()
    shared = "cabinet-view-" + digest(view)[:16] + ".js"
    files[shared] = view
    editor = editor_asset(files, "footer",
                          'import {createFooterRenderer} from "./' + shared + '";\n'
                          'import {z as footerSession} from "./index-CJqLr70B.js";\n'
                          'const renderFooter = createFooterRenderer(h, footerSession);\n')
    name = editor_asset(files, "scripts")
    anchor = '{path:"/contact-directory",name:"ContactDirectory"'
    main = swap(main, anchor, '{path:"/settings/appearance",name:"CabinetAppearance",meta:{requiresAuth:!0},'
                'component:()=>import("./' + editor + '")},'
                '{path:"/settings/scripts",name:"CabinetScripts",meta:{requiresAuth:!0},'
                'component:()=>import("./' + name + '")},' + anchor)
    settings = '{icon:"lucide-settings",label:__("Settings"),onClick:()=>{i.isSettingsOpen=!0},condition:()=>Lce(o.data)}'
    menu = settings
    for path, label, icon in (("appearance", "Оформление сайта", "lucide-layout-grid"),
                              ("scripts", "Скрипты сайта", "lucide-code")):
        menu += (',{icon:"' + icon + '",label:"' + label + '",'
                 'onClick:()=>window.location.assign("/lms/settings/' + path + '"),'
                 'condition:()=>o.data?.name==="Administrator"&&e.currentRoute.value.query.personalLearning!=="1"}')
    main = swap(main, settings, menu)
    guard = 'if(deniedPage)return n(deniedPage);'
    main = swap(main, guard, guard + 'if((t.name==="CabinetScripts"||t.name==="CabinetAppearance")&&o&&'
                '(r.data?.name!=="Administrator"||t.query.personalLearning==="1"))'
                'return n({name:"Courses",replace:true});')
    outlet = 'default:q(()=>[(R(),G(l,{key:S(n).query.personalLearning==="1"?"personal":"default"}))])'
    main = swap(main, outlet, outlet[:-2] + ',J(SchoolFooter)])')
    main = swap(main, 'let m5t=PYe(),Sa=Kr(VIt);',
                'import {createSchoolFooter} from "./' + shared + '";'
                'const SchoolFooter=createSchoolFooter(gt,U,Oe,ac,Mg,cabinetPage);let m5t=PYe(),Sa=Kr(VIt);')
    loader = (HERE / "script_loader.mjs").read_text(encoding="utf8")
    main = swap(main, 'Sa.use(ck);', 'installCabinetScripts(ck);Sa.use(ck);')
    return main + "\n" + loader.replace("export function ", "function ")


def template(source, new_entry):
    # All three sites now use the same navigation. Their other imports stay distinct.
    styles = (HERE / "guest_login.css").read_text(encoding="utf8")
    styles += "\n" + (HERE / "footer.css").read_text(encoding="utf8")
    source = swap(source, "</head>", "<style>\n" + styles + "</style></head>")
    return swap(source, ENTRY, new_entry, 4)


def assemble(base):
    require({name: digest(blob) for name, blob in base.items()} == PINS, "Base release mismatch")
    text = {name: blob.decode("utf8") for name, blob in base.items()}
    api, utils = backend(text["api.py"], text["utils.py"])
    files = {"api.py": api.encode(), "utils.py": utils.encode()}
    for name in (POLICY, SCRIPTS, FOOTER):
        module = HERE / name
        if not module.is_file():
            module = HERE.parents[1] / "lms" / "lms" / name
        files[name] = module.read_text(encoding="utf8").encode()
    for key, data in files.items():
        compile(data, key, "exec")
    stats = dashboard(text[STATS]).encode()
    page = "cabinet-progress-" + digest(stats)[:16] + ".js"
    files[page] = stats
    main = appearance(files, catalogue(files, text, entry(text[ENTRY], page))).encode()
    script = "cabinet-index-" + digest(main)[:16] + ".js"
    files[script] = main
    files[HTML] = template(text[HTML], script).encode()
    return files


def release_id(files):
    return digest(json.dumps({name: digest(blob) for name, blob in files.items()}, sort_keys=True).encode())[:20]


if __name__ == "__main__":
    src, dest = map(Path, sys.argv[1:])
    files = assemble({name: (src / name).read_bytes() for name in PINS})
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        file = dest / name
        if file.exists():
            require(file.read_bytes() == data, "Different output already exists")
        else:
            with file.open("xb") as target:
                target.write(data)
    print(release_id(files), *files)
