import csv
import glob
import os
import pickle
import json

from acdh_xml_pyutils.xml import NSMAP as nsmap
from acdh_tei_pyutils.tei import TeiReader
from acdh_tei_pyutils.utils import extract_fulltext
from tqdm import tqdm

from utils import get_id_and_title, gsheet_to_df, process_pmb_ids


print("data crunching")
with open("project.json", "r", encoding="utf-8") as f:
    image_base_url = json.load(f)["image_base_url"].rstrip("/")
# Seiten, deren Bild auf R2 liegt (siehe make_image_concordance.py)
with open("image_concordance.csv", encoding="utf-8") as f:
    pages_with_image = {row["page_id"] for row in csv.DictReader(f)}
sheet_id = "1cM9idjHpz-h_sr5DpO_UcVE3bJGI9pu2jwMM3OuJpxA"

df = gsheet_to_df(sheet_id)
files = sorted(glob.glob("exports/*/metadata.xml"))
df = df.set_index("TranskribusDocId")
lookup_dict = df.to_dict("index")
data = []
for doc_i, x in tqdm(enumerate(files), total=len(files)):
    heads, tail = os.path.split(x)
    item = {}
    try:
        next_doc = TeiReader(files[doc_i + 1])
        title_str = next_doc.any_xpath(".//title")[0].text
        item["next_doc_title"] = get_id_and_title(title_str)[1]
        item["next_doc_id"] = int(next_doc.any_xpath("//docId")[0].text)
    except IndexError:
        item["next_doc_id"] = None
        item["next_doc_title"] = None
    if doc_i > 0:
        prev_doc = TeiReader(files[doc_i - 1])
        title_str = prev_doc.any_xpath(".//title")[0].text
        item["prev_doc_title"] = get_id_and_title(title_str)[1]
        item["prev_doc_id"] = int(prev_doc.any_xpath("//docId")[0].text)
    else:
        item["prev_doc_id"] = None
        item["prev_doc_title"] = None
    doc = TeiReader(x)
    title_str = doc.any_xpath(".//title")[0].text
    item["doc_id"], item["title"] = get_id_and_title(title_str)
    item["nr_of_pages"] = int(doc.any_xpath(".//nrOfPages")[0].text)
    item["transkribus_id"] = int(doc.any_xpath("//docId")[0].text)
    try:
        item["metadata"] = lookup_dict[item["transkribus_id"]]
    except KeyError:
        item["metadata"] = {}
        print(f'no match for doc {x} with {item["transkribus_id"]}')
    if item["metadata"]:
        item["quote"] = f'{item["metadata"]["Mappennummer1"]}: {item["metadata"]["Titel"]}'
        item["pmb_tuples"] = process_pmb_ids(item["metadata"]["PMB"])
    pages = sorted(glob.glob(f"{heads}/page/*.xml"))
    item["pages"] = []
    for i, x in enumerate(pages, start=1):
        doc = TeiReader(x)
        heads, tail = os.path.split(x)
        page = {}
        page["page_nr"] = i
        page["page_id"] = tail.replace(".xml", "")
        # Bilder liegen auf Cloudflare R2, benannt nach der page_id
        # (siehe make_image_concordance.py und make_image_derivatives.py)
        if page["page_id"] in pages_with_image:
            page["image_url"] = f'{image_base_url}/view/{page["page_id"]}.jpg'
            page["thumb_url"] = f'{image_base_url}/thumb/{page["page_id"]}.jpg'
        else:
            page["image_url"] = page["thumb_url"] = None
        try:
            page["next_page"] = os.path.split(pages[i])[-1].replace(".xml", "")
        except IndexError:
            page["next_page"] = None
        if i == 1:
            page["prev_page"] = None
        else:
            page["prev_page"] = os.path.split(pages[i - 2])[-1].replace(".xml", "")
        lines = doc.tree.xpath("//page:TextLine", namespaces=nsmap)
        line_objects = []
        for x in lines:
            line = {}
            line["id"] = x.attrib["id"]
            line["text"] = extract_fulltext(x)
            line_objects.append(line)
        page["lines"] = line_objects
        item["pages"].append(page)
    data.append(item)

print("writing temp files")
with open("data.pickle", "wb") as fp:
    pickle.dump(sorted(data, key=lambda x: x["doc_id"]), fp, protocol=pickle.HIGHEST_PROTOCOL)
with open("data.json", "w", encoding="utf-8") as fp:
    json.dump(sorted(data, key=lambda x: x["doc_id"]), fp, ensure_ascii=False, indent=2)

print("done with data processing")
