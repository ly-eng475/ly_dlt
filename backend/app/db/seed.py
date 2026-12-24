"""园区智营罗盘（ParkOps Agent）扩容正式业务初始化数据（幂等写入）。

数据规模：
- 6 栋核心楼宇（A1/A2/B1/B2/C1/D1）
- 48 个空间单元（32 个已租 + 16 个空置，含 9 套空置超 30 天房源及 B2-305）
- 32 家在园企业档案（覆盖 7 大行业、完整物业维保范围边界）
- 12 条企业招商需求线索（含星云科技 600㎡/3年租期核心案例）
- 10 份正式 Policy RAG 文档（4 大类 + 2 份已过期政策对照 + 1 份内部招商资料权限对照）
- 18 条统一企业服务工单（policy_application / enterprise_request / repair_request 全状态覆盖）
- 4 条招商跟进任务与 4 类 RBAC 账号（含受限入驻租户账号）
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    Building,
    Lead,
    LeasingFollowupTask,
    PolicyDocument,
    ServiceTicket,
    Tenant,
    Unit,
    User,
)

DEFAULT_PROPERTY_SCOPE = [
    "中央空调与风机盘管维修",
    "公共区域及标准强弱电线路检修",
    "给排水主管道与卫生间设施维修",
    "公共电梯、门禁梯控及消防设施维护",
]

DEFAULT_PROPERTY_EXCLUDED = [
    "企业自购办公电脑与打印机",
    "企业自建机房服务器与网络交换设备",
    "企业专属生产加工产线设备",
]


def seed_database(session: Session, scale: str | None = None) -> dict[str, int]:
    """幂等写入园区智营罗盘业务数据（lite=基准核心数据，full=简历级 12,316 条全量数据）。"""
    effective_scale = (scale or os.getenv("SEED_SCALE", "full")).strip().lower()
    counts = {
        "buildings": 0,
        "units": 0,
        "tenants": 0,
        "users": 0,
        "leads": 0,
        "policies": 0,
        "tickets": 0,
        "leasing_tasks": 0,
    }
    today = date.today()
    now = datetime.now(timezone.utc)

    # 1. 6 栋园区楼宇
    building_specs = [
        {
            "code": "A1",
            "name": "星河科创中心 A1 栋",
            "building_type": "研发办公",
            "total_floors": 14,
            "standard_floor_height_m": 4.2,
            "floor_load_kn": 3.5,
            "allowed_industries": ["人工智能", "软件信息", "集成电路", "科技服务", "数字经济"],
            "property_fee_per_sqm": 18.0,
            "base_rent_floor": 78.0,
            "address": "星河大道 188 号 A1 栋",
            "amenities": ["双回路供电", "万兆光纤入户", "路演大厅", "地下智慧车库", "员工餐厅"],
        },
        {
            "code": "A2",
            "name": "数字经济创新港 A2 栋",
            "building_type": "研发办公",
            "total_floors": 12,
            "standard_floor_height_m": 4.5,
            "floor_load_kn": 4.0,
            "allowed_industries": ["人工智能", "软件信息", "云计算", "大数据", "低空经济"],
            "property_fee_per_sqm": 19.0,
            "base_rent_floor": 80.0,
            "address": "星河大道 188 号 A2 栋",
            "amenities": ["独立机房预留", "高速梯控", "共享会议中心", "24h 空调加时供应"],
        },
        {
            "code": "B1",
            "name": "智能装备研发楼 B1 栋",
            "building_type": "轻型研发中试",
            "total_floors": 8,
            "standard_floor_height_m": 5.2,
            "floor_load_kn": 6.5,
            "allowed_industries": ["光电传感", "物联网硬件", "智能装备", "集成电路", "新能源"],
            "property_fee_per_sqm": 15.0,
            "base_rent_floor": 64.0,
            "address": "星河大道 188 号 B1 栋",
            "amenities": ["2吨货梯", "防静电地坪", "独立新风排风", "研发实验室上下水"],
        },
        {
            "code": "B2",
            "name": "星河智造工坊 B2 栋",
            "building_type": "智能制造厂房",
            "total_floors": 6,
            "standard_floor_height_m": 6.5,
            "floor_load_kn": 12.0,
            "allowed_industries": ["智能装备", "机器人", "新能源", "光电传感", "物联网硬件"],
            "property_fee_per_sqm": 12.0,
            "base_rent_floor": 52.0,
            "address": "星河大道 188 号 B2 栋",
            "amenities": ["3吨工业货梯", "独立卸货月台", "高配工业电力", "重型承重地坪", "环评集中排风"],
        },
        {
            "code": "C1",
            "name": "星河总部独栋 C1 座",
            "building_type": "独栋总部",
            "total_floors": 5,
            "standard_floor_height_m": 4.8,
            "floor_load_kn": 5.0,
            "allowed_industries": ["人工智能", "集成电路", "企业总部", "新能源", "软件信息"],
            "property_fee_per_sqm": 22.0,
            "base_rent_floor": 92.0,
            "address": "星河湖畔路 66 号 C1 座",
            "amenities": ["独立楼宇冠名权", "专属电梯厅", "屋顶花园", "VIP 车位"],
        },
        {
            "code": "D1",
            "name": "生命科学创新楼 D1 栋",
            "building_type": "生物医药研发",
            "total_floors": 8,
            "standard_floor_height_m": 4.8,
            "floor_load_kn": 5.0,
            "allowed_industries": ["生物医药", "医疗器械", "新材料", "精准检测"],
            "property_fee_per_sqm": 20.0,
            "base_rent_floor": 82.0,
            "address": "星河东路 99 号 D1 栋",
            "amenities": ["实验废水集中预处理", "独立排风井", "洁净室改造预留", "危化品暂存点"],
        },
    ]
    building_map: dict[str, Building] = {}
    for spec in building_specs:
        b = session.scalar(select(Building).where(Building.code == spec["code"]))
        if b is None:
            b = Building(**spec)
            session.add(b)
            counts["buildings"] += 1
        building_map[spec["code"]] = b
    session.flush()

    # 2. 48 个空间单元（32 个已租 + 16 个空置，含多套空置 > 30 天科技空间 + B2-305）
    # (b_code, unit_code, floor, area, height, load_kn, list_rent, floor_rent, status, vacant_days, tags)
    unit_specs: list[tuple[str, str, int, float, float, float, float, float, str, int, list[str]]] = [
        # --- 16 套空置可租空间（9 套空置超 30 天，精准支撑例 1 与例 2） ---
        ("A2", "A2-0802", 8, 620.0, 4.5, 4.0, 92.0, 80.0, "available", 46, ["精装带工位", "独立机房位", "科技企业优选"]),
        ("A1", "A1-0902", 9, 580.0, 4.2, 3.5, 90.0, 78.0, "available", 54, ["精装交付", "双面采光", "可即租即用"]),
        ("A1", "A1-1105", 11, 1080.0, 4.5, 4.0, 98.0, 84.0, "available", 68, ["整层可分", "共享路演厅同层", "高新优选"]),
        ("A2", "A2-0601", 6, 460.0, 4.5, 4.0, 91.0, 80.0, "available", 38, ["南向精装", "24h空调独立计量"]),
        ("A2", "A2-1003", 10, 780.0, 4.5, 4.0, 95.0, 82.0, "available", 82, ["AI算力专线预留", "会议室齐全"]),
        ("A1", "A1-0302", 3, 310.0, 4.2, 3.5, 88.0, 78.0, "available", 18, ["初创科技精装", "近电梯厅"]),
        ("B1", "B1-0402", 4, 520.0, 5.2, 6.5, 74.0, 64.0, "available", 44, ["防静电地坪", "轻研发中试"]),
        ("B1", "B1-0701", 7, 880.0, 5.2, 6.5, 72.0, 64.0, "available", 63, ["芯片测试间预留", "大跨度空间"]),
        ("B1", "B1-0203", 2, 390.0, 5.2, 6.5, 75.0, 65.0, "available", 21, ["货梯直达", "独立上下水"]),
        ("B2", "B2-0102", 1, 860.0, 6.8, 15.0, 65.0, 54.0, "available", 52, ["首层重型承重", "直通卸货区", "三相工业电"]),
        ("B2", "B2-0301", 3, 1380.0, 6.2, 10.0, 62.0, 52.0, "available", 95, ["大跨度无柱", "适配机器人总装中试"]),
        ("B2", "B2-0502", 5, 640.0, 6.0, 10.0, 60.0, 52.0, "available", 27, ["轻型智造产线", "采光良好"]),
        ("C1", "C1-0101", 1, 2100.0, 4.8, 5.0, 108.0, 94.0, "available", 74, ["独栋冠名权", "湖景露台", "专属电梯"]),
        ("C1", "C1-0301", 3, 1250.0, 4.8, 5.0, 104.0, 92.0, "available", 19, ["总部研发层", "精装接待厅"]),
        ("D1", "D1-0502", 5, 680.0, 4.8, 5.0, 94.0, 82.0, "available", 41, ["洁净实验室预留", "独立排风井"]),
        ("D1", "D1-0703", 7, 420.0, 4.8, 5.0, 92.0, 82.0, "available", 15, ["生物医药研发办公", "废水预处理接入"]),
        # --- 32 套已出租空间（与 32 家在园企业 1:1 绑定，明确含 B2-305） ---
        ("B2", "B2-305", 3, 480.0, 6.2, 10.0, 64.0, 54.0, "leased", 0, ["智能硬件测试间", "中央空调独立末端"]),
        ("A1", "A1-0401", 4, 450.0, 4.2, 3.5, 92.0, 78.0, "leased", 0, ["精装研发办公"]),
        ("A1", "A1-0402", 4, 520.0, 4.2, 3.5, 93.0, 78.0, "leased", 0, ["算法研发区"]),
        ("A1", "A1-0501", 5, 380.0, 4.2, 3.5, 91.0, 78.0, "leased", 0, ["精装办公"]),
        ("A1", "A1-0602", 6, 610.0, 4.2, 3.5, 94.0, 80.0, "leased", 0, ["大模型研发专区"]),
        ("A1", "A1-0703", 7, 740.0, 4.2, 3.5, 95.0, 80.0, "leased", 0, ["高新软件专区"]),
        ("A1", "A1-0801", 8, 490.0, 4.2, 3.5, 93.0, 80.0, "leased", 0, ["数字文创办公"]),
        ("A1", "A1-1002", 10, 820.0, 4.2, 3.5, 96.0, 82.0, "leased", 0, ["芯片设计中心"]),
        ("A1", "A1-1201", 12, 950.0, 4.5, 4.0, 99.0, 84.0, "leased", 0, ["区域研发中心"]),
        ("A2", "A2-0201", 2, 420.0, 4.5, 4.0, 90.0, 80.0, "leased", 0, ["云计算办公"]),
        ("A2", "A2-0302", 3, 560.0, 4.5, 4.0, 92.0, 80.0, "leased", 0, ["人工智能实验室"]),
        ("A2", "A2-0401", 4, 680.0, 4.5, 4.0, 93.0, 80.0, "leased", 0, ["大数据运营中心"]),
        ("A2", "A2-0502", 5, 510.0, 4.5, 4.0, 91.0, 80.0, "leased", 0, ["工业软件研发"]),
        ("A2", "A2-0701", 7, 790.0, 4.5, 4.0, 94.0, 82.0, "leased", 0, ["低空智联研发"]),
        ("A2", "A2-0901", 9, 860.0, 4.5, 4.0, 96.0, 82.0, "leased", 0, ["视觉算法中心"]),
        ("A2", "A2-1102", 11, 1020.0, 4.5, 4.0, 98.0, 84.0, "leased", 0, ["智算平台总部"]),
        ("B1", "B1-0101", 1, 650.0, 5.5, 8.0, 74.0, 64.0, "leased", 0, ["传感中试实验室"]),
        ("B1", "B1-0301", 3, 540.0, 5.2, 6.5, 73.0, 64.0, "leased", 0, ["物联网硬件研发"]),
        ("B1", "B1-0502", 5, 720.0, 5.2, 6.5, 74.0, 64.0, "leased", 0, ["芯片封测验证"]),
        ("B1", "B1-0601", 6, 480.0, 5.2, 6.5, 72.0, 64.0, "leased", 0, ["车载电子测试"]),
        ("B1", "B1-0802", 8, 610.0, 5.2, 6.5, 75.0, 65.0, "leased", 0, ["精密仪器组装"]),
        ("B2", "B2-0101", 1, 1120.0, 6.8, 15.0, 65.0, 54.0, "leased", 0, ["重载机器人装配"]),
        ("B2", "B2-0201", 2, 960.0, 6.5, 12.0, 64.0, 54.0, "leased", 0, ["激光雷达中试"]),
        ("B2", "B2-0202", 2, 740.0, 6.5, 12.0, 63.0, 54.0, "leased", 0, ["储能变流器产线"]),
        ("B2", "B2-0401", 4, 880.0, 6.0, 10.0, 62.0, 52.0, "leased", 0, ["光伏微逆中试"]),
        ("B2", "B2-0402", 4, 780.0, 6.0, 10.0, 62.0, 52.0, "leased", 0, ["工业自动化装配"]),
        ("C1", "C1-0201", 2, 1600.0, 4.8, 5.0, 106.0, 92.0, "leased", 0, ["半导体总部办公"]),
        ("C1", "C1-0401", 4, 1450.0, 4.8, 5.0, 108.0, 94.0, "leased", 0, ["新能源总部结算"]),
        ("C1", "C1-0501", 5, 1320.0, 4.8, 5.0, 110.0, 94.0, "leased", 0, ["人工智能总部"]),
        ("D1", "D1-0201", 2, 620.0, 4.8, 5.0, 93.0, 82.0, "leased", 0, ["创新药分子实验室"]),
        ("D1", "D1-0302", 3, 540.0, 4.8, 5.0, 92.0, 82.0, "leased", 0, ["体外诊断研发"]),
        ("D1", "D1-0601", 6, 760.0, 4.8, 5.0, 95.0, 84.0, "leased", 0, ["高端医疗器械"]),
    ]
    unit_map: dict[str, Unit] = {}
    for b_code, u_code, floor, area, height, load_kn, list_r, floor_r, st, v_days, tags in unit_specs:
        unit = session.scalar(select(Unit).where(Unit.unit_code == u_code))
        if unit is None:
            unit = Unit(
                building_id=building_map[b_code].id,
                unit_code=u_code,
                floor=floor,
                area_sqm=area,
                floor_height_m=height,
                load_kn=load_kn,
                list_rent_per_sqm=list_r,
                floor_rent_per_sqm=floor_r,
                status=st,
                vacant_days=v_days,
                tags=tags,
            )
            session.add(unit)
            counts["units"] += 1
        unit_map[u_code] = unit
    session.flush()

    # 3. 32 家在园企业档案（覆盖 7 大行业，含 B2-305 的星云智联科技有限公司）
    # (company, industry, quals, tier, contact, phone, headcount, rev_wan, tax_wan, unit_code, days_left, exp_sig, exp_note)
    tenant_specs = [
        ("星云智联科技有限公司", "人工智能", ["高新技术企业", "专精特新"], "重点企业", "李明", "13810003050", 65, 5800.0, 340.0, "B2-305", 210, True, "二期算法研发团队扩容，计划增租 600㎡ 研发办公空间。"),
        ("云枢数据科技有限公司", "软件信息", ["高新技术企业"], "成长型", "韩雪峰", "13700112233", 52, 4200.0, 210.0, "A1-0401", 38, False, ""),
        ("深瞳视觉智能有限公司", "人工智能", ["高新技术企业", "专精特新"], "重点企业", "陈嘉伟", "13801020304", 78, 6900.0, 410.0, "A1-0402", 185, False, ""),
        ("灵犀互动软件有限公司", "软件信息", ["科技型中小企业"], "孵化期", "王晓敏", "13901122334", 34, 1850.0, 88.0, "A1-0501", 410, False, ""),
        ("启元大模型科技有限公司", "人工智能", ["高新技术企业", "瞪羚企业"], "重点企业", "赵天成", "13602233445", 92, 9200.0, 560.0, "A1-0602", 320, True, "计划明年设立算力调度研发中心。"),
        ("智汇云帆软件有限公司", "软件信息", ["高新技术企业", "专精特新"], "重点企业", "苏婉清", "13933445566", 86, 6400.0, 390.0, "A1-0703", 240, False, ""),
        ("光年数字交互有限公司", "软件信息", ["科技型中小企业"], "成长型", "周子豪", "13512340011", 45, 2300.0, 115.0, "A1-0801", 510, False, ""),
        ("硅基微电子设计有限公司", "集成电路", ["高新技术企业", "专精特新"], "重点企业", "吴东升", "13823450022", 104, 11800.0, 740.0, "A1-1002", 290, False, ""),
        ("天枢智能算力有限公司", "人工智能", ["高新技术企业", "专精特新小巨人"], "龙头企业", "郑博文", "13934560033", 136, 16500.0, 1080.0, "A1-1201", 615, False, ""),
        ("极光云原生科技有限公司", "软件信息", ["高新技术企业"], "成长型", "许晨曦", "13745670044", 48, 3100.0, 165.0, "A2-0201", 155, False, ""),
        ("千寻认知人工智能有限公司", "人工智能", ["高新技术企业", "瞪羚企业"], "重点企业", "林思远", "13856780055", 72, 6200.0, 355.0, "A2-0302", 420, False, ""),
        ("数海联邦数据科技有限公司", "软件信息", ["高新技术企业", "专精特新"], "重点企业", "高鹏飞", "13667890066", 84, 7500.0, 460.0, "A2-0401", 86, False, ""),
        ("匠芯工业软件有限公司", "软件信息", ["专精特新"], "成长型", "马志强", "13578900077", 58, 3900.0, 225.0, "A2-0502", 370, False, ""),
        ("翼航低空智联科技有限公司", "人工智能", ["高新技术企业"], "重点企业", "何俊杰", "13889010088", 90, 8100.0, 490.0, "A2-0701", 495, True, "无人机航电软件测试需求增长，预计新增 400㎡。"),
        ("极视感知科技有限公司", "人工智能", ["高新技术企业", "专精特新"], "重点企业", "朱文涛", "13990120099", 102, 9800.0, 610.0, "A2-0901", 260, False, ""),
        ("星辰智算平台有限公司", "人工智能", ["高新技术企业", "专精特新小巨人"], "龙头企业", "宋明轩", "13701230100", 145, 19200.0, 1260.0, "A2-1102", 700, False, ""),
        ("慧感微纳传感有限公司", "光电传感", ["高新技术企业", "专精特新"], "重点企业", "梁宇航", "13812340111", 74, 6700.0, 405.0, "B1-0101", 190, False, ""),
        ("智联物端硬件有限公司", "光电传感", ["科技型中小企业"], "成长型", "谢伟明", "13623450122", 56, 3400.0, 175.0, "B1-0301", 335, False, ""),
        ("芯测半导体验证有限公司", "集成电路", ["高新技术企业", "专精特新"], "重点企业", "罗建军", "13934560133", 82, 8900.0, 540.0, "B1-0502", 440, False, ""),
        ("驰光车载电子有限公司", "光电传感", ["高新技术企业"], "成长型", "蔡志峰", "13545670144", 60, 4600.0, 260.0, "B1-0601", 65, False, ""),
        ("精测光学仪器有限公司", "智能装备", ["专精特新"], "成长型", "丁浩宇", "13756780155", 68, 5200.0, 305.0, "B1-0802", 280, False, ""),
        ("巨臂协作机器人有限公司", "智能装备", ["高新技术企业", "专精特新小巨人"], "龙头企业", "魏国强", "13867890166", 132, 15400.0, 960.0, "B2-0101", 580, False, ""),
        ("科锐光电传感有限公司", "光电传感", ["高新技术企业", "专精特新"], "重点企业", "彭建国", "13822334455", 110, 9600.0, 590.0, "B2-0201", 72, True, "二期激光雷达产线获批，计划增租 B2 栋中试空间。"),
        ("绿能储能科技有限公司", "新能源", ["高新技术企业"], "重点企业", "唐志远", "13644556677", 88, 8400.0, 510.0, "B2-0202", 430, False, ""),
        ("曜阳微逆光伏科技有限公司", "新能源", ["高新技术企业", "瞪羚企业"], "重点企业", "傅立新", "13978900177", 95, 10200.0, 620.0, "B2-0401", 315, False, ""),
        ("锐控工业自动化有限公司", "智能装备", ["高新技术企业", "专精特新"], "重点企业", "曹永明", "13789010188", 85, 7800.0, 470.0, "B2-0402", 225, False, ""),
        ("华峰集成电路总部有限公司", "集成电路", ["高新技术企业", "总部企业"], "龙头企业", "沈建平", "13890120199", 190, 28600.0, 2150.0, "C1-0201", 820, False, ""),
        ("蓝鲸新能源结算总部有限公司", "新能源", ["高新技术企业", "总部企业"], "龙头企业", "范明德", "13601230200", 168, 24500.0, 1890.0, "C1-0401", 640, False, ""),
        ("智核人工智能总部有限公司", "人工智能", ["高新技术企业", "总部企业", "专精特新小巨人"], "龙头企业", "邱泽宇", "13912340211", 210, 31200.0, 2420.0, "C1-0501", 910, False, ""),
        ("星途生物医药有限公司", "生物医药", ["高新技术企业"], "重点企业", "方静宜", "13555667788", 64, 5100.0, 290.0, "D1-0201", 520, False, ""),
        ("迈瑞康精准诊断有限公司", "生物医药", ["高新技术企业", "专精特新"], "重点企业", "杜晓琳", "13823450222", 76, 6800.0, 415.0, "D1-0302", 345, False, ""),
        ("诺华泰医疗器械有限公司", "生物医药", ["高新技术企业", "瞪羚企业"], "重点企业", "叶景明", "13734560233", 92, 9100.0, 560.0, "D1-0601", 480, False, ""),
    ]
    tenant_map: dict[str, Tenant] = {}
    for (
        cname,
        ind,
        quals,
        tier,
        contact,
        phone,
        hc,
        rev,
        tax,
        u_code,
        days_left,
        exp_sig,
        exp_note,
    ) in tenant_specs:
        tenant = session.scalar(select(Tenant).where(Tenant.company_name == cname))
        if tenant is None:
            u = unit_map[u_code]
            b = session.get(Building, u.building_id)
            prop_fee = (b.property_fee_per_sqm if b else 18.0) * u.area_sqm
            tenant = Tenant(
                company_name=cname,
                industry=ind,
                qualifications=quals,
                enterprise_tier=tier,
                contact_name=contact,
                contact_phone=phone,
                headcount=hc,
                annual_revenue_wan=rev,
                tax_contribution_wan=tax,
                unit_id=u.id,
                lease_start_date=today - timedelta(days=730 - days_left),
                lease_end_date=today + timedelta(days=days_left),
                monthly_rent=round(u.area_sqm * (u.list_rent_per_sqm * 0.95), 2),
                property_fee_monthly=round(prop_fee, 2),
                property_service_scope=list(DEFAULT_PROPERTY_SCOPE),
                property_service_excluded=list(DEFAULT_PROPERTY_EXCLUDED),
                expansion_signal=exp_sig,
                expansion_note=exp_note,
                status="active",
            )
            session.add(tenant)
            counts["tenants"] += 1
        tenant_map[cname] = tenant
    session.flush()

    # 4. 3 类园区内部运营工作人员 RBAC 账号（系统仅限园区工作人员使用）
    staff_specs = [
        ("wang_director", "王志远", "park_admin", "园区经营管理层", None),
        ("chen_leasing", "陈明远", "leasing_manager", "产业招商部", None),
        ("zhao_dispatch", "赵建华", "ops_dispatcher", "物业与企服调度中心", None),
    ]
    user_map: dict[str, User] = {}
    for username, display_name, role, department, bound_tid in staff_specs:
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                display_name=display_name,
                role=role,
                department=department,
                tenant_id=bound_tid,
                password_hash=hash_password("Park@2026"),
                is_active=True,
            )
            session.add(user)
            counts["users"] += 1
        user_map[username] = user

    # 停用历史遗留的外部租户登录账号，确保仅园区运营工作人员可访问
    legacy_tenants = session.scalars(select(User).where(User.role == "tenant_user")).all()
    for lt in legacy_tenants:
        lt.is_active = False
    session.flush()

    # 5. 12 条企业招商需求线索（含例 1 核心「星云科技」）
    leasing_uid = user_map["chen_leasing"].id
    lead_specs = [
        ("星云科技", "人工智能", "李明", "13810003050", 600.0, 88.0, 4.0, 3.5, 36, ["研发办公"], ["高新技术企业", "专精特新"], 75, 45, "AI研发团队扩编，需 600㎡ 左右精装研发办公空间，意向签约 3 年，要求测算 3 年租金与补贴净成本并安排明天回访。"),
        ("领航智算科技有限公司", "人工智能", "沈浩然", "13810248801", 750.0, 94.0, 4.2, 3.5, 36, ["研发办公"], ["高新技术企业", "专精特新"], 88, 40, "需要独立机房位与双回路供电，优先考虑数字经济创新港 A2 栋。"),
        ("擎天精密机器人有限公司", "机器人", "顾振华", "13910965520", 850.0, 58.0, 6.0, 10.0, 36, ["智能制造厂房"], ["高新技术企业", "专精特新"], 95, 60, "协作机器人总装中试，需首层重型承重地坪、三相工业电与卸货月台。"),
        ("华芯微电子研究院", "集成电路", "陆文博", "13601889932", 2000.0, 105.0, 4.5, 4.5, 60, ["独栋总部"], ["高新技术企业", "总部企业"], 180, 75, "设立华东研发总部，要求独栋冠名权与总部税收贡献返还政策测算。"),
        ("量子云图软件有限公司", "软件信息", "钱思敏", "13711223344", 450.0, 89.0, 4.0, 3.5, 24, ["研发办公"], ["高新技术企业"], 52, 30, "偏好精装拎包入驻，30 天内可进场。"),
        ("捷翼低空飞行器有限公司", "低空经济", "孙志宏", "13822335566", 1050.0, 92.0, 4.2, 4.0, 36, ["研发办公", "轻型研发中试"], ["瞪羚企业"], 110, 55, "需要研发办公+飞控测试一体化空间。"),
        ("微澜生物技术有限公司", "生物医药", "周慧芳", "13533446677", 650.0, 90.0, 4.5, 4.5, 36, ["生物医药研发"], ["高新技术企业"], 60, 50, "需独立排风井及实验废水预处理条件。"),
        ("睿驰自动驾驶科技有限公司", "人工智能", "吴明凯", "13944557788", 1200.0, 96.0, 4.5, 4.0, 36, ["研发办公", "独栋总部"], ["高新技术企业", "专精特新"], 130, 65, "需要地下车位配比及算力专线接入。"),
        ("金石新能源电池有限公司", "新能源", "郑海涛", "13655668899", 1350.0, 60.0, 6.0, 10.0, 48, ["智能制造厂房"], ["高新技术企业"], 120, 70, "储能电芯中试测试，要求大跨度无柱厂房。"),
        ("光核光子传感有限公司", "光电传感", "冯晓东", "13766779900", 500.0, 72.0, 5.0, 6.0, 36, ["轻型研发中试"], ["专精特新"], 48, 35, "需防静电地坪与万级洁净间改造预留。"),
        ("智策数据要素有限公司", "软件信息", "程雪梅", "13877880011", 320.0, 86.0, 4.0, 3.5, 24, ["研发办公"], ["科技型中小企业"], 32, 25, "初创成长团队，重点关注首年租金补贴与人才公寓。"),
        ("博济创新医疗器械有限公司", "医疗器械", "杨建波", "13988991122", 420.0, 90.0, 4.5, 4.5, 36, ["生物医药研发"], ["高新技术企业"], 44, 45, "二类医疗器械研发测试，需要标准上下水与洁净区。"),
    ]
    lead_map: dict[str, Lead] = {}
    for (
        cname,
        ind,
        contact,
        phone,
        area,
        budget,
        min_h,
        min_l,
        lease_m,
        pref_types,
        quals,
        hc,
        move_days,
        spec_req,
    ) in lead_specs:
        lead = session.scalar(select(Lead).where(Lead.company_name == cname))
        if lead is None:
            lead = Lead(
                company_name=cname,
                industry=ind,
                contact_name=contact,
                contact_phone=phone,
                required_area_sqm=area,
                budget_per_sqm=budget,
                min_floor_height_m=min_h,
                min_load_kn=min_l,
                desired_lease_months=lease_m,
                preferred_building_types=pref_types,
                qualifications=quals,
                headcount=hc,
                expected_move_in_date=today + timedelta(days=move_days),
                special_requirements=spec_req,
                status="new",
                assigned_user_id=leasing_uid,
            )
            session.add(lead)
            counts["leads"] += 1
        lead_map[cname] = lead
    session.flush()

    # 6. 10 份正式 Policy RAG 文档（4 大类 + 2 份过期对照 + 1 份内部权限对照）
    policy_specs = [
        {
            "policy_code": "POL-2026-01",
            "title": "星河智谷人工智能与科技企业租金补贴实施办法",
            "doc_type": "产业扶持政策",
            "category": "租金补贴",
            "visibility": "public",
            "version": "v2026.2",
            "applicable_industries": ["人工智能", "软件信息", "集成电路", "低空经济", "数字经济"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "科技型中小企业"],
            "applicable_building_types": ["研发办公", "独栋总部"],
            "max_subsidy_amount": 60.0,
            "subsidy_rate": 0.30,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "status": "active",
            "source_filename": "POL-2026-01_科技企业租金补贴办法.md",
            "content": (
                "# 第一章 适用范围与对象\n"
                "本办法适用于入驻星河科创中心 A1 栋、数字经济创新港 A2 栋及星河总部独栋 C1 座的科技企业，"
                "重点覆盖人工智能、软件信息、大数据、低空经济与集成电路设计产业。\n\n"
                "# 第二章 租金补贴标准\n"
                "1. 经认定的高新技术企业或省级以上专精特新企业，签约 3 年及以上且入驻研发办公空间的，"
                "首年给予实付租金 30% 的专项补贴，单家企业年度补贴上限 60 万元；\n"
                "2. 对租用园区空置超过 30 天重点科技房源的新入驻企业，额外叠加 1 个月装修免租期支持；\n"
                "3. 科技型中小企业给予首年 20% 租金补贴，单家上限 30 万元。\n\n"
                "# 第三章 申报流程与合规说明\n"
                "企业入驻满 6 个月后通过园区统一企业服务工单中心（ticket_type=policy_application）提交申报材料，"
                "园区企服专员提供预审辅导，最终补贴资格以管委会正式审批公示为准。"
            ),
        },
        {
            "policy_code": "POL-2026-02",
            "title": "智能制造、机器人与光电传感中试厂房扶持细则",
            "doc_type": "产业扶持政策",
            "category": "租金补贴",
            "visibility": "public",
            "version": "v2026.1",
            "applicable_industries": ["智能装备", "机器人", "新能源", "光电传感", "物联网硬件"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "瞪羚企业"],
            "applicable_building_types": ["智能制造厂房", "轻型研发中试"],
            "max_subsidy_amount": 80.0,
            "subsidy_rate": 0.25,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "status": "active",
            "source_filename": "POL-2026-02_智造中试厂房扶持细则.md",
            "content": (
                "# 第一章 适用楼宇\n"
                "面向入驻智能装备研发楼 B1 栋及星河智造工坊 B2 栋的智能装备、机器人、光电传感与新能源企业。\n\n"
                "# 第二章 补贴额度\n"
                "租期不低于 3 年的企业给予厂房年度实付租金 25% 补贴，并对洁净车间、防静电地坪及电力增容改造费用"
                "按核定投资额 15% 给予一次性资助，年度合并最高 80 万元。\n\n"
                "# 第三章 验收与履约\n"
                "需通过园区环保及安全生产验收，由园区企服部门协助对接区工信局完成项目备案。"
            ),
        },
        {
            "policy_code": "POL-2026-03",
            "title": "专精特新与高新技术企业研发及落户资助政策",
            "doc_type": "产业扶持政策",
            "category": "研发资助",
            "visibility": "public",
            "version": "v2026.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "专精特新小巨人"],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 50.0,
            "subsidy_rate": 0.12,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "status": "active",
            "source_filename": "POL-2026-03_高新专精特新资助.md",
            "content": (
                "# 第一章 资助条件\n"
                "工商与税务关系落户星河智谷产业园的国家级高新技术企业、省级专精特新企业及小巨人企业。\n\n"
                "# 第二章 资助标准\n"
                "1. 新迁入或新认定高新技术企业给予 20 万元落户奖励；\n"
                "2. 专精特新企业叠加最高 30 万元算力与研发仪器购置资助，单家累计不超过 50 万元。\n\n"
                "# 第三章 受理窗口\n"
                "每年 3 月与 9 月集中受理，企业可通过企业综合服务台提交政策申请工单预约预审。"
            ),
        },
        {
            "policy_code": "POL-2026-04",
            "title": "星河智谷高层次创新人才住房补贴与个税激励办法",
            "doc_type": "人才补贴政策",
            "category": "人才奖励",
            "visibility": "public",
            "version": "v2026.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "科技型中小企业"],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 40.0,
            "subsidy_rate": 0.08,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2027, 12, 31),
            "status": "active",
            "source_filename": "POL-2026-04_高层次人才激励办法.md",
            "content": (
                "# 第一章 激励对象\n"
                "在园科技企业的核心研发工程师、硕士及以上学历人才与海外高层次创业人才。\n\n"
                "# 第二章 补贴明细\n"
                "提供每人每年 6000 元人才公寓租房补贴，年薪 40 万元以上核心骨干给予地方个税贡献专项奖励，"
                "单家企业年度累计人才激励总额不超过 40 万元。"
            ),
        },
        {
            "policy_code": "POL-2024-99",
            "title": "2024年度初创企业过渡期租金减免办法（已废止）",
            "doc_type": "产业扶持政策",
            "category": "租金补贴",
            "visibility": "public",
            "version": "v2024.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["科技型中小企业", "高新技术企业"],
            "applicable_building_types": ["研发办公"],
            "max_subsidy_amount": 100.0,
            "subsidy_rate": 0.50,
            "effective_date": date(2024, 1, 1),
            "expiry_date": date(2025, 12, 31),
            "status": "expired",
            "source_filename": "POL-2024-99_过期过渡期减免办法.md",
            "content": (
                "# 过渡期专项减免（已过期废止）\n"
                "2024 年度入驻的初创科技企业享受首年 50% 租金减免，本办法已于 2025 年 12 月 31 日正式到期废止，不再受理新申报。"
            ),
        },
        {
            "policy_code": "POL-2023-88",
            "title": "2023年度集成电路流片临时补贴通知（已废止）",
            "doc_type": "产业扶持政策",
            "category": "研发资助",
            "visibility": "public",
            "version": "v2023.1",
            "applicable_industries": ["集成电路"],
            "applicable_qualifications": ["高新技术企业"],
            "applicable_building_types": ["研发办公", "独栋总部"],
            "max_subsidy_amount": 200.0,
            "subsidy_rate": 0.40,
            "effective_date": date(2023, 1, 1),
            "expiry_date": date(2024, 12, 31),
            "status": "expired",
            "source_filename": "POL-2023-88_过期流片补贴.md",
            "content": (
                "# 集成电路流片临时补贴（已过期）\n"
                "本通知仅适用于 2023-2024 年流片项目，已于 2024 年底自动失效。"
            ),
        },
        {
            "policy_code": "SOP-2026-01",
            "title": "园区企业入驻办理与政务企服标准操作指南",
            "doc_type": "企业服务 SOP",
            "category": "企业服务",
            "visibility": "public",
            "version": "v2026.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": [],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 0.0,
            "subsidy_rate": 0.0,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2029, 12, 31),
            "status": "active",
            "source_filename": "SOP-2026-01_企业入驻与企服指南.md",
            "content": (
                "# 第一章 入驻办理流程\n"
                "新签约企业持正式租赁合同与营业执照，按序办理：1. 押金核验；2. 物业现场验房与钥匙移交；"
                "3. 信息化部开通千兆光纤、人脸门禁与车辆月卡；4. 企服专员开具注册地址证明并建档。\n\n"
                "# 第二章 统一工单服务渠道\n"
                "在园企业政策申请（policy_application）、常规诉求（enterprise_request）及设施报修（repair_request）"
                "均通过统一企业服务工单中心受理，普通诉求 24-48 小时响应。"
            ),
        },
        {
            "policy_code": "SOP-2026-02",
            "title": "园区物业设施设备报修受理、服务边界与应急处置规范",
            "doc_type": "企业服务 SOP",
            "category": "物业维保",
            "visibility": "public",
            "version": "v2026.3",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": [],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 0.0,
            "subsidy_rate": 0.0,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2029, 12, 31),
            "status": "active",
            "source_filename": "SOP-2026-02_物业报修边界与应急规范.md",
            "content": (
                "# 第一章 物业标准维保范围\n"
                "园区物业负责维护楼宇公共及交付标准设施：中央空调风机盘管不制冷/异响、公共强弱电线路与配电箱、"
                "给排水主管道及公共卫生间、电梯梯控、门禁闸机与消防喷淋设施。空调类报修由暖通空调组（张师傅）受理，"
                "强弱电类由供配电组（李师傅）受理，给排水与消防由综合维修组（王师傅）受理。\n\n"
                "# 第二章 非物业维保范围\n"
                "企业自购办公电脑、打印机、自建机房服务器及专属工业生产产线设备不属于园区免费维保范围，仅可提供有偿协助对接。\n\n"
                "# 第三章 紧急安全事件红线\n"
                "凡涉及火灾、起火冒烟、电梯困人、触电、严重爆管漏水等危及人身安全的紧急事件，一律不走常规工单审批流，"
                "立即拨打园区 24 小时消控应急值班电话 022-88669119 或 119 报警并启动应急预案。"
            ),
        },
        {
            "policy_code": "LEA-2026-01",
            "title": "园区空间租赁合同履约、免租期与装修验收管理规范",
            "doc_type": "租赁规范",
            "category": "租赁管理",
            "visibility": "public",
            "version": "v2026.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": [],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 0.0,
            "subsidy_rate": 0.0,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2029, 12, 31),
            "status": "active",
            "source_filename": "LEA-2026-01_租赁与装修管理规范.md",
            "content": (
                "# 第一章 标准租期与免租期\n"
                "研发办公与厂房标准起租期为 2 至 5 年，按面积给予 1 至 2 个月装修免租期，押金标准为两月租金及两月物业费合计。\n\n"
                "# 第二章 二次装修审批\n"
                "租户进场二次装修须提前 5 个工作日提交施工图纸至物业工程部备案，严禁擅自改动消防喷淋与承重墙结构。"
            ),
        },
        {
            "policy_code": "INT-2026-01",
            "title": "【内部】园区招商底价授权体系与大客户阶梯折扣内部指引",
            "doc_type": "招商资料",
            "category": "内部招商政策",
            "visibility": "internal",
            "version": "v2026.1",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": [],
            "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
            "max_subsidy_amount": 0.0,
            "subsidy_rate": 0.0,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "status": "active",
            "source_filename": "INT-2026-01_内部招商底价指引.md",
            "content": (
                "# 内部招商底价授权矩阵（仅限园区内部管理与招商人员查阅，严禁对外披露）\n"
                "1. A1/A2 研发办公楼底价红线为 78-80 元/㎡·月，空置超 60 天房源招商经理可给到 92 折；\n"
                "2. B2 智造厂房底价红线为 52-54 元/㎡·月，签约 3 年以上且为专精特新企业可申请 2 个月免租期；\n"
                "3. 低于底价报价或免租期超 2 个月须提交园区总经理专项审批。"
            ),
        },
    ]
    for spec in policy_specs:
        existing = session.scalar(
            select(PolicyDocument).where(PolicyDocument.policy_code == spec["policy_code"])
        )
        if existing is None:
            session.add(PolicyDocument(**spec))
            counts["policies"] += 1
    session.flush()

    # 7. 18 条统一企业服务工单初始样本（覆盖三类 ticket_type 与 5 种状态）
    ticket_specs = [
        ("TK-2026-0001", "repair_request", "星云智联科技有限公司", "B2-305", "暖通空调", "B2-305 会议室中央空调送风异响检修", "会议室顶部风机盘管低频共振异响，希望工程师傅上门检查紧固。", "medium", "assigned", "张师傅", "暖通空调组", 24, "李明（星云智联）", "赵建华", ""),
        ("TK-2026-0002", "repair_request", "云枢数据科技有限公司", "A1-0401", "强弱电", "A1-0401 办公区照明回路跳闸排查", "东侧工位区域照明空气开关频繁跳闸，请求物业电工排查线路。", "high", "in_progress", "李师傅", "供配电组", 12, "韩雪峰", "赵建华", ""),
        ("TK-2026-0003", "repair_request", "科锐光电传感有限公司", "B2-0201", "强弱电", "B2-0201 中试车间工业配电箱测温巡检", "产线满负荷运行期间申请配电箱红外测温与接线紧固。", "high", "resolved", "李师傅", "供配电组", 12, "彭建国", "赵建华", ""),
        ("TK-2026-0004", "repair_request", "绿能储能科技有限公司", "B2-0202", "给排水消防", "B2-0202 公共茶水间下水管道疏通", "茶水间水槽排水缓慢，需要物业综合维修组疏通主管道。", "medium", "closed", "王师傅", "给排水消防组", 24, "唐志远", "赵建华", "赵建华"),
        ("TK-2026-0005", "repair_request", "深瞳视觉智能有限公司", "A1-0402", "暖通空调", "A1-0402 研发区空调温控面板失灵", "南侧研发区空调面板无响应，无法调节设定温度。", "medium", "open", "", "", 24, "陈嘉伟", "", ""),
        ("TK-2026-0006", "repair_request", "智汇云帆软件有限公司", "A1-0703", "门禁电梯", "A1-0703 东侧玻璃门电磁锁松动", "刷卡开门后门禁电磁锁吸合不牢，存在延迟落锁现象。", "medium", "assigned", "李师傅", "供配电组", 24, "苏婉清", "赵建华", ""),
        ("TK-2026-0007", "repair_request", "巨臂协作机器人有限公司", "B2-0101", "给排水消防", "B2-0101 卸货区卷帘门限位校准", "电动卷帘门上升至顶部限位略低，影响大型货车卸货。", "high", "in_progress", "王师傅", "给排水消防组", 12, "魏国强", "赵建华", ""),
        ("TK-2026-0008", "repair_request", "星途生物医药有限公司", "D1-0201", "暖通空调", "D1-0201 实验室新风机组滤网更换", "季度例行实验室新风初效滤网更换与风压检测。", "low", "resolved", "张师傅", "暖通空调组", 48, "方静宜", "赵建华", ""),
        ("TK-2026-0009", "policy_application", "星云智联科技有限公司", "B2-305", "租金补贴申请", "星云智联 2026 年度高新技术企业租金补贴预审", "提交租赁合同与高新证书，申请人工智能与智造扶持政策补贴预审。", "medium", "in_progress", "周清雅", "企业服务组", 48, "李明（星云智联）", "赵建华", ""),
        ("TK-2026-0010", "policy_application", "启元大模型科技有限公司", "A1-0602", "研发资助申请", "专精特新与算力采购资助项目申报辅导", "申请 2026 春季专精特新研发资助，预约企服专员核对审计报告。", "medium", "open", "", "", 48, "赵天成", "", ""),
        ("TK-2026-0011", "policy_application", "天枢智能算力有限公司", "A1-1201", "人才激励申请", "18 名核心研发骨干人才公寓租房补贴批量申报", "已整理硕士及以上研发人员名单与社保记录，请求企服中心复核。", "medium", "assigned", "周清雅", "企业服务组", 48, "郑博文", "赵建华", ""),
        ("TK-2026-0012", "policy_application", "硅基微电子设计有限公司", "A1-1002", "租金补贴申请", "集成电路设计企业首年 30% 租金补贴兑现材料初审", "承租满 6 个月，申请按 POL-2026-01 办法提交半年度补贴。", "medium", "resolved", "周清雅", "企业服务组", 48, "吴东升", "赵建华", ""),
        ("TK-2026-0013", "policy_application", "诺华泰医疗器械有限公司", "D1-0601", "人才激励申请", "海归首席科学家高层次人才激励政策对接", "咨询高层次创新人才个税奖励申报时间窗口与材料模板。", "low", "closed", "周清雅", "企业服务组", 48, "叶景明", "赵建华", "赵建华"),
        ("TK-2026-0014", "enterprise_request", "翼航低空智联科技有限公司", "A2-0701", "门禁车位", "新增 12 名新入职工程师人脸门禁与地下车位月卡", "本月新入职 12 名研发人员，申请开通 A2 栋梯控及地库月卡。", "medium", "open", "", "", 24, "何俊杰", "", ""),
        ("TK-2026-0015", "enterprise_request", "数海联邦数据科技有限公司", "A2-0401", "会议场地", "预约 A1 栋共享路演厅举办行业生态发布会", "申请下周四下午使用共享路演厅 4 小时并需基础音视频支持。", "low", "assigned", "周清雅", "企业服务组", 24, "高鹏飞", "赵建华", ""),
        ("TK-2026-0016", "enterprise_request", "华峰集成电路总部有限公司", "C1-0201", "政务代办", "工商经营范围变更场地使用证明开具", "企业新增芯片测试服务经营范围，申请园区开具标准场地证明。", "medium", "resolved", "周清雅", "企业服务组", 24, "沈建平", "赵建华", ""),
        ("TK-2026-0017", "enterprise_request", "极视感知科技有限公司", "A2-0901", "空调加时", "周末版本发布申请 A2-0901 区域中央空调加时供应", "本周六 9:00-20:00 研发加班，申请开通加班空调计量。", "low", "closed", "张师傅", "暖通空调组", 24, "朱文涛", "赵建华", "赵建华"),
        ("TK-2026-0018", "enterprise_request", "星辰智算平台有限公司", "A2-1102", "网络专线", "申请弱电井千兆冗余光纤二线入户协调", "新增运营商备份专线，需物业与信息化部协调弱电井穿线许可。", "high", "in_progress", "李师傅", "供配电组", 24, "宋明轩", "赵建华", ""),
    ]
    for (
        tno,
        ttype,
        cname,
        ucode,
        cat,
        title,
        desc,
        prio,
        st,
        assignee,
        group,
        sla,
        creator,
        assigner,
        closer,
    ) in ticket_specs:
        existing = session.scalar(select(ServiceTicket).where(ServiceTicket.ticket_no == tno))
        if existing is None:
            ent = tenant_map.get(cname)
            session.add(
                ServiceTicket(
                    ticket_no=tno,
                    ticket_type=ttype,
                    enterprise_id=ent.id if ent else None,
                    company_name=cname,
                    unit_code=ucode,
                    category=cat,
                    title=title,
                    description=desc,
                    priority=prio,
                    status=st,
                    assignee_name=assignee,
                    assignee_group=group,
                    sla_hours=sla,
                    due_at=now + timedelta(hours=sla),
                    verified_in_scope=True,
                    verification_note="已核验企业承租状态与园区服务边界。",
                    resolution_summary="已完成现场处置并经企业确认。" if st in ("resolved", "closed") else "",
                    created_by=creator,
                    assigned_by=assigner,
                    closed_by=closer,
                )
            )
            counts["tickets"] += 1

    # 8. 4 条初始招商跟进任务
    task_specs = [
        ("LT-2026-0001", "领航智算科技有限公司", "A2-1003", str(today + timedelta(days=1)) + " 14:30", "陈明远", 92.0, 36, 1, "携带 A2-1003 平面图及双回路配电参数上门拜访。"),
        ("LT-2026-0002", "擎天精密机器人有限公司", "B2-0102", str(today + timedelta(days=2)) + " 10:00", "陈明远", 58.0, 36, 2, "现场复核首层 15kN 承重与 3 吨货梯尺寸，沟通 B2 补贴细则。"),
        ("LT-2026-0003", "华芯微电子研究院", "C1-0101", str(today + timedelta(days=3)) + " 15:00", "陈明远", 104.0, 60, 2, "安排园区总经理联合接待，洽谈 C1 独栋冠名方案。"),
        ("LT-2026-0004", "微澜生物技术有限公司", "D1-0502", str(today + timedelta(days=2)) + " 16:00", "陈明远", 90.0, 36, 1, "联合工程部对接 D1-0502 排风井与废水管路改造方案。"),
    ]
    for tno, cname, ucode, ftime, assignee, rent, lm, fm, notes in task_specs:
        existing = session.scalar(
            select(LeasingFollowupTask).where(LeasingFollowupTask.task_no == tno)
        )
        if existing is None:
            ld = lead_map.get(cname)
            session.add(
                LeasingFollowupTask(
                    task_no=tno,
                    lead_id=ld.id if ld else None,
                    company_name=cname,
                    unit_code=ucode,
                    followup_time=ftime,
                    assignee_name=assignee,
                    proposed_rent_per_sqm=rent,
                    lease_months=lm,
                    free_months=fm,
                    notes=notes,
                    status="scheduled",
                    created_by="chen_leasing",
                )
            )
            counts["leasing_tasks"] += 1

    session.commit()
    if effective_scale == "full":
        from app.db.seed_scale import seed_full_scale_expansion

        extra = seed_full_scale_expansion(session)
        for key, val in extra.items():
            counts[key] = counts.get(key, 0) + val
    return counts
