"""星河智谷产业园正式业务初始化数据（幂等写入）。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import Building, Lead, PolicyDocument, Tenant, Unit, User, WorkOrder


def seed_database(session: Session) -> dict[str, int]:
    """幂等写入星河智谷产业园基础账号、楼宇房源、政策文档、招商线索、在园企业与工单。"""
    counts = {
        "users": 0,
        "buildings": 0,
        "units": 0,
        "policies": 0,
        "leads": 0,
        "tenants": 0,
        "work_orders": 0,
    }
    today = date.today()
    now = datetime.now(timezone.utc)

    # 1. 工作人员账号（4 类 RBAC 角色）
    staff_specs = [
        ("chen_leasing", "陈明远", "leasing_manager", "产业招商部"),
        ("lin_director", "林致远", "approval_director", "园区运营管理中心"),
        ("zhou_service", "周清雅", "service_specialist", "企业服务部"),
        ("wu_admin", "吴承志", "admin", "数字化运营部"),
    ]
    user_map: dict[str, User] = {}
    for username, display_name, role, department in staff_specs:
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                display_name=display_name,
                role=role,
                department=department,
                password_hash=hash_password("Park@2026"),
                is_active=True,
            )
            session.add(user)
            counts["users"] += 1
        user_map[username] = user
    session.flush()

    # 2. 园区核心楼宇（3 栋）
    building_specs = [
        {
            "code": "A1",
            "name": "星河科创中心 A 栋",
            "building_type": "研发办公",
            "total_floors": 12,
            "standard_floor_height_m": 4.2,
            "floor_load_kn": 3.5,
            "allowed_industries": ["人工智能", "软件信息", "集成电路设计", "数字文创", "生物医药研发"],
            "property_fee_per_sqm": 18.0,
            "base_rent_floor": 78.0,
            "address": "星河大道 188 号 A 栋",
            "amenities": ["双回路供电", "万兆光纤入户", "共享路演厅", "地下智慧车库", "员工餐厅"],
        },
        {
            "code": "B2",
            "name": "星河智造工坊 B 栋",
            "building_type": "智能制造厂房",
            "total_floors": 5,
            "standard_floor_height_m": 6.5,
            "floor_load_kn": 12.0,
            "allowed_industries": ["智能装备", "机器人", "新能源器件", "储能设备", "光电传感", "物联网硬件"],
            "property_fee_per_sqm": 12.0,
            "base_rent_floor": 52.0,
            "address": "星河大道 188 号 B 栋",
            "amenities": ["3吨货梯", "独立卸货平台", "高配工业电力", "环评集中排风预留", "重型地坪"],
        },
        {
            "code": "C1",
            "name": "星河总部独栋 C1 座",
            "building_type": "独栋总部",
            "total_floors": 4,
            "standard_floor_height_m": 4.8,
            "floor_load_kn": 5.0,
            "allowed_industries": ["人工智能", "集成电路", "企业总部", "金融科技", "绿色能源"],
            "property_fee_per_sqm": 22.0,
            "base_rent_floor": 92.0,
            "address": "星河湖畔路 66 号 C1 座",
            "amenities": ["独立冠名权", "专属电梯厅", "屋顶花园", "VIP 地下车位", "会议接待中心"],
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

    # 3. 房源资产（6 套可租 + 5 套已租）
    unit_specs = [
        # 可租房源
        ("A1", "A1-0601", 6, 320.0, 4.2, 3.5, 95.0, 80.0, "available", ["精装交付", "南向采光"]),
        ("A1", "A1-0902", 9, 580.0, 4.2, 3.5, 98.0, 82.0, "available", ["精装带工位", "独立机房位", "高层视野"]),
        ("A1", "A1-1105", 11, 1100.0, 4.5, 4.0, 102.0, 85.0, "available", ["整层可分", "双面采光", "会议室齐全"]),
        ("B2", "B2-0102", 1, 850.0, 6.8, 15.0, 65.0, 54.0, "available", ["首层重型承重", "直通卸货区", "三相工业电"]),
        ("B2", "B2-0301", 3, 1400.0, 6.0, 10.0, 62.0, 52.0, "available", ["大跨度无柱", "货梯直达", "适配中试产线"]),
        ("C1", "C1-0101", 1, 2200.0, 4.8, 5.0, 110.0, 94.0, "available", ["独栋冠名", "湖景露台", "专属电梯"]),
        # 已租房源（对应 5 家在园企业）
        ("A1", "A1-0402", 4, 450.0, 4.2, 3.5, 94.0, 80.0, "leased", ["精装办公"]),
        ("B2", "B2-0201", 2, 960.0, 6.2, 12.0, 64.0, 54.0, "leased", ["洁净中试车间"]),
        ("A1", "A1-0703", 7, 620.0, 4.2, 3.5, 96.0, 82.0, "leased", ["软件研发专区"]),
        ("B2", "B2-0402", 4, 780.0, 6.0, 10.0, 62.0, 52.0, "leased", ["工业配电增容"]),
        ("A1", "A1-0501", 5, 360.0, 4.2, 3.5, 95.0, 80.0, "leased", ["生物医药研发办公"]),
    ]
    unit_map: dict[str, Unit] = {}
    for b_code, u_code, floor, area, height, load_kn, list_rent, floor_rent, status_val, tags in unit_specs:
        unit = session.scalar(select(Unit).where(Unit.unit_code == u_code))
        if unit is None:
            unit = Unit(
                building_id=building_map[b_code].id,
                unit_code=u_code,
                floor=floor,
                area_sqm=area,
                floor_height_m=height,
                load_kn=load_kn,
                list_rent_per_sqm=list_rent,
                floor_rent_per_sqm=floor_rent,
                status=status_val,
                tags=tags,
            )
            session.add(unit)
            counts["units"] += 1
        unit_map[u_code] = unit
    session.flush()

    # 4. 产业政策文档（6 份完整政策）
    policy_specs = [
        {
            "policy_code": "XH-POL-2026-01",
            "title": "星河智谷人工智能与软件企业租金补贴办法",
            "category": "租金补贴",
            "applicable_industries": ["人工智能", "软件信息", "集成电路设计"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "科技型中小企业"],
            "applicable_building_types": ["研发办公", "独栋总部"],
            "max_subsidy_amount": 60.0,
            "subsidy_rate": 0.30,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "source_filename": "XH-POL-2026-01_人工智能租金补贴办法.md",
            "content": (
                "# 第一章 适用范围\n"
                "本办法适用于入驻星河科创中心 A 栋（研发办公）及星河总部独栋 C1 座（独栋总部），"
                "主营人工智能、大模型算法、软件信息服务与集成电路设计的科技企业。\n\n"
                "# 第二章 补贴标准\n"
                "对经认定的高新技术企业或省级以上专精特新企业，首年给予实付租金 30% 的专项补贴，"
                "单家企业年度补贴上限为 60 万元；科技型中小企业给予 20% 租金补贴，上限 30 万元。\n\n"
                "# 第三章 申报与兑现\n"
                "企业正式签约并满 6 个月后，凭租赁合同、纳税证明与资质证书向企业服务部提交申报，经审核后按半年度拨付。"
            ),
        },
        {
            "policy_code": "XH-POL-2026-02",
            "title": "智能制造与机器人产业中试厂房扶持细则",
            "category": "租金补贴",
            "applicable_industries": ["智能装备", "机器人", "新能源器件", "光电传感", "储能设备"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "瞪羚企业"],
            "applicable_building_types": ["智能制造厂房"],
            "max_subsidy_amount": 80.0,
            "subsidy_rate": 0.25,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "source_filename": "XH-POL-2026-02_智造厂房扶持细则.md",
            "content": (
                "# 第一章 适用楼宇与产业\n"
                "本细则专门面向入驻星河智造工坊 B 栋（智能制造厂房）的智能装备、工业机器人、光电传感及新能源器件企业。\n\n"
                "# 第二章 厂房租金与改造补贴\n"
                "符合行业准入且租期不低于 3 年的企业，给予厂房年度租金 25% 的补贴，同时对洁净车间、承重加固与电力增容"
                "改造费用按核定投资额的 15% 给予一次性资助，两项合并年度最高 80 万元。\n\n"
                "# 第三章 履约要求\n"
                "企业需通过园区环保与安全生产验收，承诺入驻后 2 年内保持正常研发中试产出。"
            ),
        },
        {
            "policy_code": "XH-POL-2026-03",
            "title": "专精特新与高新技术企业落户及研发资助政策",
            "category": "研发资助",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["高新技术企业", "专精特新"],
            "applicable_building_types": ["研发办公", "智能制造厂房", "独栋总部"],
            "max_subsidy_amount": 50.0,
            "subsidy_rate": 0.10,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "source_filename": "XH-POL-2026-03_高新与专精特新资助.md",
            "content": (
                "# 第一章 资助对象\n"
                "凡工商注册与税务关系落户星河智谷产业园的国家级高新技术企业、省级专精特新企业及国家级专精特新小巨人企业均可申报。\n\n"
                "# 第二章 奖励额度\n"
                "1. 新迁入或新认定高新技术企业给予 20 万元一次性落户奖励；\n"
                "2. 专精特新企业额外叠加 30 万元研发设备与算力采购资助，单家最高 50 万元。\n\n"
                "# 第三章 申报周期\n"
                "每年 3 月与 9 月集中受理，企业服务部提供全流程申报辅导。"
            ),
        },
        {
            "policy_code": "XH-POL-2026-04",
            "title": "星河智谷高层次创新人才住房与个税激励办法",
            "category": "人才奖励",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "科技型中小企业"],
            "applicable_building_types": ["研发办公", "智能制造厂房", "独栋总部"],
            "max_subsidy_amount": 40.0,
            "subsidy_rate": 0.08,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2027, 12, 31),
            "source_filename": "XH-POL-2026-04_高层次人才激励办法.md",
            "content": (
                "# 第一章 激励范围\n"
                "面向星河智谷在园科技企业的核心研发骨干、硕士及以上学历工程师与海归高层次人才。\n\n"
                "# 第二章 资助标准\n"
                "按企业研发团队人数给予每人每年 5000 元人才公寓租房补贴，对年薪超过 40 万元的核心研发人员给予专项奖励，"
                "单家企业年度累计人才激励总额不超过 40 万元。"
            ),
        },
        {
            "policy_code": "XH-POL-2026-05",
            "title": "园区总部经济与区域结算中心税收贡献返还办法",
            "category": "税收返还",
            "applicable_industries": ["人工智能", "集成电路", "企业总部", "金融科技", "绿色能源"],
            "applicable_qualifications": ["高新技术企业", "专精特新", "总部企业"],
            "applicable_building_types": ["独栋总部", "研发办公"],
            "max_subsidy_amount": 120.0,
            "subsidy_rate": 0.20,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2029, 12, 31),
            "source_filename": "XH-POL-2026-05_总部经济税收返还办法.md",
            "content": (
                "# 第一章 认定条件\n"
                "承租星河总部独栋 C1 座或园区研发办公面积达到 1000 平方米以上、年营业收入超过 5000 万元的区域总部或研发总部企业。\n\n"
                "# 第二章 财政贡献奖励\n"
                "前三年按企业对园区地方留存税收贡献的 20% 给予产业发展奖励，单家企业年度最高奖励 120 万元，并享有独立楼宇冠名审批绿色通道。"
            ),
        },
        {
            "policy_code": "XH-POL-2026-06",
            "title": "优质在园企业扩租与续约稳企专项扶持办法",
            "category": "入驻扶持",
            "applicable_industries": ["全行业"],
            "applicable_qualifications": ["在园续租企业", "高新技术企业", "专精特新"],
            "applicable_building_types": ["研发办公", "智能制造厂房", "独栋总部"],
            "max_subsidy_amount": 35.0,
            "subsidy_rate": 0.15,
            "effective_date": date(2026, 1, 1),
            "expiry_date": date(2028, 12, 31),
            "source_filename": "XH-POL-2026-06_在园扩租续约扶持办法.md",
            "content": (
                "# 第一章 稳企对象\n"
                "在星河智谷产业园连续履约满 2 年且无欠费记录的存量租户，在合同到期前 90 天内启动续约或在园区内新增扩租面积的，适用本办法。\n\n"
                "# 第二章 续租与扩租优惠\n"
                "1. 续租两年及以上可享受 1 至 2 个月装修免租期；\n"
                "2. 新增扩租面积首年给予 15% 租金减免，年度减免总额上限 35 万元；\n"
                "3. 园区企服专员优先协调同楼栋相邻房源调配与网络平滑迁移。"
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

    # 5. 招商线索（3 条代表性正式线索）
    leasing_user = user_map["chen_leasing"]
    lead_specs = [
        {
            "company_name": "领航智算科技有限公司",
            "industry": "人工智能",
            "contact_name": "沈浩然",
            "contact_phone": "13810248801",
            "required_area_sqm": 550.0,
            "budget_per_sqm": 92.0,
            "min_floor_height_m": 4.0,
            "min_load_kn": 3.0,
            "qualifications": ["高新技术企业", "专精特新"],
            "headcount": 68,
            "expected_move_in_date": today + timedelta(days=45),
            "special_requirements": "需要独立机房位与双回路供电，优先考虑星河科创中心 A 栋高层精装房源。",
            "status": "new",
            "assigned_user_id": leasing_user.id,
        },
        {
            "company_name": "擎天精密机器人有限公司",
            "industry": "机器人",
            "contact_name": "顾振华",
            "contact_phone": "13910965520",
            "required_area_sqm": 820.0,
            "budget_per_sqm": 50.0,
            "min_floor_height_m": 6.0,
            "min_load_kn": 10.0,
            "qualifications": ["高新技术企业", "专精特新"],
            "headcount": 95,
            "expected_move_in_date": today + timedelta(days=60),
            "special_requirements": "用于协作机器人总装中试，需首层高承重地坪、三相工业电与卸货平台，希望争取 50 元/㎡·月 特批价。",
            "status": "new",
            "assigned_user_id": leasing_user.id,
        },
        {
            "company_name": "华芯微电子研究院",
            "industry": "集成电路",
            "contact_name": "陆文博",
            "contact_phone": "13601889932",
            "required_area_sqm": 2000.0,
            "budget_per_sqm": 105.0,
            "min_floor_height_m": 4.5,
            "min_load_kn": 4.5,
            "qualifications": ["高新技术企业", "总部企业"],
            "headcount": 180,
            "expected_move_in_date": today + timedelta(days=75),
            "special_requirements": "计划设立华东研发总部，要求独栋冠名权、专属电梯厅及总部税收扶持政策测算。",
            "status": "new",
            "assigned_user_id": leasing_user.id,
        },
    ]
    for spec in lead_specs:
        existing = session.scalar(select(Lead).where(Lead.company_name == spec["company_name"]))
        if existing is None:
            session.add(Lead(**spec))
            counts["leads"] += 1
    session.flush()

    # 6. 在园租户档案（5 家覆盖临期、扩租、政策机会与日常运营）
    tenant_specs = [
        {
            "company_name": "云枢数据科技有限公司",
            "industry": "软件信息",
            "qualifications": ["高新技术企业"],
            "contact_name": "韩雪峰",
            "contact_phone": "13700112233",
            "headcount": 52,
            "annual_revenue_wan": 4200.0,
            "unit_id": unit_map["A1-0402"].id,
            "lease_start_date": today - timedelta(days=692),
            "lease_end_date": today + timedelta(days=38),
            "monthly_rent": 450.0 * 90.0,
            "property_fee_monthly": 450.0 * 18.0,
            "expansion_signal": False,
            "expansion_note": "",
            "status": "active",
        },
        {
            "company_name": "科锐光电传感有限公司",
            "industry": "光电传感",
            "qualifications": ["高新技术企业", "专精特新"],
            "contact_name": "彭建国",
            "contact_phone": "13822334455",
            "headcount": 110,
            "annual_revenue_wan": 8600.0,
            "unit_id": unit_map["B2-0201"].id,
            "lease_start_date": today - timedelta(days=658),
            "lease_end_date": today + timedelta(days=72),
            "monthly_rent": 960.0 * 62.0,
            "property_fee_monthly": 960.0 * 12.0,
            "expansion_signal": True,
            "expansion_note": "二期车载激光雷达产线获批，计划年内在同一楼栋新增 500㎡ 中试车间。",
            "status": "active",
        },
        {
            "company_name": "智汇云帆软件有限公司",
            "industry": "人工智能",
            "qualifications": ["高新技术企业", "专精特新"],
            "contact_name": "苏婉清",
            "contact_phone": "13933445566",
            "headcount": 76,
            "annual_revenue_wan": 5400.0,
            "unit_id": unit_map["A1-0703"].id,
            "lease_start_date": today - timedelta(days=490),
            "lease_end_date": today + timedelta(days=240),
            "monthly_rent": 620.0 * 94.0,
            "property_fee_monthly": 620.0 * 18.0,
            "expansion_signal": False,
            "expansion_note": "",
            "status": "active",
        },
        {
            "company_name": "绿能储能科技有限公司",
            "industry": "储能设备",
            "qualifications": ["高新技术企业"],
            "contact_name": "唐志远",
            "contact_phone": "13644556677",
            "headcount": 88,
            "annual_revenue_wan": 7100.0,
            "unit_id": unit_map["B2-0402"].id,
            "lease_start_date": today - timedelta(days=300),
            "lease_end_date": today + timedelta(days=430),
            "monthly_rent": 780.0 * 60.0,
            "property_fee_monthly": 780.0 * 12.0,
            "expansion_signal": False,
            "expansion_note": "",
            "status": "active",
        },
        {
            "company_name": "星途生物医药有限公司",
            "industry": "生物医药研发",
            "qualifications": ["科技型中小企业"],
            "contact_name": "方静宜",
            "contact_phone": "13555667788",
            "headcount": 40,
            "annual_revenue_wan": 2600.0,
            "unit_id": unit_map["A1-0501"].id,
            "lease_start_date": today - timedelta(days=210),
            "lease_end_date": today + timedelta(days=520),
            "monthly_rent": 360.0 * 93.0,
            "property_fee_monthly": 360.0 * 18.0,
            "expansion_signal": False,
            "expansion_note": "",
            "status": "active",
        },
    ]
    tenant_map: dict[str, Tenant] = {}
    for spec in tenant_specs:
        tenant = session.scalar(select(Tenant).where(Tenant.company_name == spec["company_name"]))
        if tenant is None:
            tenant = Tenant(**spec)
            session.add(tenant)
            counts["tenants"] += 1
        tenant_map[spec["company_name"]] = tenant
    session.flush()

    # 7. 初始典型工单（覆盖入驻交付与日常企服）
    order_specs = [
        {
            "order_no": "WO-SRV-2026-001",
            "order_type": "service",
            "category": "设备报修",
            "department": "物业工程部",
            "title": "B2-0402 绿能储能车间配电箱增容勘察",
            "description": "租户新进电池测试柜，申请对 B2-0402 区域配电箱容量评估与增容施工。",
            "priority": "high",
            "status": "in_progress",
            "sla_hours": 24,
            "due_at": now + timedelta(hours=18),
            "tenant_id": tenant_map["绿能储能科技有限公司"].id,
            "assignee_name": "赵工（物业工程部）",
            "sop_summary": "按工业厂房电力增容 SOP：24 小时内现场勘测负荷并出具配电改造预算单。",
        },
        {
            "order_no": "WO-SRV-2026-002",
            "order_type": "service",
            "category": "政策申报",
            "department": "企业服务部",
            "title": "星途生物医药 2026 年度人才住房补贴申报辅导",
            "description": "企业计划为 12 名硕士研发人员申报园区人才公寓租房补贴，请求核对材料清单。",
            "priority": "medium",
            "status": "todo",
            "sla_hours": 48,
            "due_at": now + timedelta(hours=36),
            "tenant_id": tenant_map["星途生物医药有限公司"].id,
            "assignee_name": "周清雅",
            "sop_summary": "依据《XH-POL-2026-04 星河智谷高层次创新人才住房与个税激励办法》核验学历与社保清单。",
        },
        {
            "order_no": "WO-ONB-2026-001",
            "order_type": "onboarding",
            "category": "IT网络门禁",
            "department": "信息化部",
            "title": "A1-0703 智汇云帆新增 15 张人脸识别门禁与专线扩容",
            "description": "租户新入职研发团队到位，需开通 A1 栋电梯梯控、门禁授权与双线带宽升级。",
            "priority": "medium",
            "status": "done",
            "sla_hours": 24,
            "due_at": now - timedelta(hours=6),
            "tenant_id": tenant_map["智汇云帆软件有限公司"].id,
            "assignee_name": "刘工（信息化部）",
            "sop_summary": "完成人脸底库同步、楼宇闸机下发及千兆光纤端口测试验收。",
        },
    ]
    for spec in order_specs:
        existing = session.scalar(select(WorkOrder).where(WorkOrder.order_no == spec["order_no"]))
        if existing is None:
            session.add(WorkOrder(**spec))
            counts["work_orders"] += 1

    session.commit()
    return counts
