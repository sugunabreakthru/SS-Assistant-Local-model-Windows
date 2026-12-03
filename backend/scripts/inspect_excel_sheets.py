import zipfile
import xml.etree.ElementTree as ET

wb_path = r"C:\Users\abcom\Downloads\Table_Column_Description.xlsx"
with zipfile.ZipFile(wb_path, 'r') as z:
    # Read workbook.xml to get sheet names
    wb_xml = z.read('xl/workbook.xml')
    root = ET.fromstring(wb_xml)
    ns = {'main': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    sheets = root.find('main:sheets', ns)
    print("Sheets in workbook:")
    for s in sheets:
        print(" - ", s.attrib.get('name'))

