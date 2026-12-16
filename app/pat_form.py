"""ช่องแนบรูปของฟอร์ม PAT Document M2 (Web AIS)

แต่ละช่อง: (รหัสช่อง, Section, ชื่อ Section, ชื่อช่องตามฟอร์ม, ชื่อสั้นสำหรับตั้งชื่อไฟล์)
ลำดับในรายการ = ลำดับในฟอร์มและลำดับไฟล์ตอนดาวน์โหลด
ทุกช่องแนบได้หลายรูป ช่องถือว่าครบเมื่อมีอย่างน้อย 1 รูป หรือถูกทำเครื่องหมายว่า "ไม่ใช้กับงานนี้"
"""

# ประเภทการไปหน้างานที่ใช้รูปกรอก Task PAT Document
PAT_VISIT_TYPES = ("ONSVC5G", "ONSVC4G")

SLOTS = [
    ("1",    "1",  "Site Info",          "Site Photo",                                                     "Site_Photo"),
    ("1.4",  "1",  "Site Info",          "Bill Of Quantity (Main)",                                        "BoQ"),
    ("2.1",  "2",  "Routing",            "Routing Photo",                                                  "Routing"),
    ("3.1",  "3",  "Core Assign",        "Core Assign Photo",                                              "Core_Assign"),
    ("4.1",  "4",  "Install Information", "Guide Map",                                                     "Guide_Map"),
    ("6.1",  "6",  "Site Base Station",  "รูป Location Base Station",                                       "BS_Location"),
    ("6.2",  "6",  "Site Base Station",  "รูปด้านหน้าตู้ Base มุมกว้าง",                                      "BS_Cabinet_Wide"),
    ("6.3",  "6",  "Site Base Station",  "รูปด้านหน้าตู้ Base เห็นอุปกรณ์ชัดเจน (เปิดตู้)",                       "BS_Cabinet_Open"),
    ("6.4",  "6",  "Site Base Station",  "รูป Single Switch ถ่ายเห็น Port ชัดเจน",                             "Single_Switch_Port"),
    ("6.5",  "6",  "Site Base Station",  "รูป IPRAN ถ่ายเห็น Port ชัดเจน",                                    "IPRAN_Port"),
    ("6.6",  "6",  "Site Base Station",  "รูปหน้ากล่อง New ODF/Existing ODF (ปิดตู้)",                          "ODF_Closed"),
    ("6.7",  "6",  "Site Base Station",  "รูป New ODF/Existing ODF ถ่ายเห็น Port ชัดเจน (เปิดตู้)",              "ODF_Port"),
    ("6.8",  "6",  "Site Base Station",  "รูป Label ที่ Patch Cord ที่ SSW/IPRAN",                             "Label_PatchCord_SW"),
    ("6.9",  "6",  "Site Base Station",  "รูป Label ที่ Patch Cord ที่ New ODF/Existing ODF",                   "Label_PatchCord_ODF"),
    ("7.1",  "7",  "Site Customer",      "รูป ODF, SW, Router ภายใน Rack Customer (Red mark อุปกรณ์แต่ละตัว)", "Rack_Customer"),
    ("7.2",  "7",  "Site Customer",      "รูป ODF/Terminal Box ปิดกล่อง",                                      "TB_Closed"),
    ("7.3",  "7",  "Site Customer",      "รูป ODF/Terminal Box เปิดกล่อง (เห็น Connector, Patch cord ชัดเจน)",  "TB_Open"),
    ("7.4",  "7",  "Site Customer",      "รูป Label Patch Cord",                                              "Label_PatchCord"),
    ("7.5",  "7",  "Site Customer",      "รูป Label LAN Cable Switch to Router",                              "Label_LAN_SW_Router"),
    ("7.6",  "7",  "Site Customer",      "รูป Label LAN Cable Switch AP",                                     "Label_LAN_SW_AP"),
    ("7.7",  "7",  "Site Customer",      "รูป Label ที่ติด ODF/Terminal Box",                                  "Label_ODF_TB"),
    ("7.8",  "7",  "Site Customer",      "รูป Label ที่ติด AC Power",                                          "Label_AC_Power"),
    ("7.9",  "7",  "Site Customer",      "รูป Name plate Cable ที่สาย Fiber optic ก่อนเข้า ODF",                 "Nameplate_Fiber"),
    ("7.10", "7",  "Site Customer",      "รูปวัสดุกันบาด (ลูกยางหรือใส่ไก่)",                                    "Cable_Protection"),
    ("8.1",  "8",  "Internal Wiring",    "แนวเดินสายภายในลูกค้า ช่วงที่ 1 (ODF ไปยังฝ้าเพดาน)",                    "Wiring_1"),
    ("8.2",  "8",  "Internal Wiring",    "ช่วงที่ 2 (ฝ้าเพดานไปยังช่องชาฟท์)",                                   "Wiring_2"),
    ("8.3",  "8",  "Internal Wiring",    "ช่วงที่ 3 (ฝ้าเพดานไปยังภายนอกอาคาร)",                                 "Wiring_3"),
    ("8.4",  "8",  "Internal Wiring",    "ช่วงที่ 4 (ภายนอกอาคารไปยังตอนนอก)",                                   "Wiring_4"),
    ("9.1",  "9",  "Acceptance Test",    "รูปผล Test OTDR Core 1",                                            "OTDR_Core1"),
    ("9.2",  "9",  "Acceptance Test",    "รูปผล Test OTDR Core 2",                                            "OTDR_Core2"),
    ("9.3",  "9",  "Acceptance Test",    "รูปผล Test Ping",                                                   "Test_Ping"),
    ("9.4",  "9",  "Acceptance Test",    "รูปผล Test Speed",                                                  "Test_Speed"),
    ("10.1", "10", "Installation Report", "Installation Report (IR)",                                         "Installation_Report"),
    ("11.1", "11", "Last Mile",          "รูป Location Customer หน้า Site ลูกค้าเห็นชื่อบริษัทชัดเจน",             "Customer_Location"),
    ("11.2", "11", "Last Mile",          "รูปเจ้าหน้าที่ Onsite แต่งกายชุดปฏิบัติงาน AWN ยืนอยู่หน้าลูกค้า",        "Onsite_Staff"),
    ("11.3", "11", "Last Mile",          "รูปภาพเพิ่มเติม",                                                    "Additional"),
]
