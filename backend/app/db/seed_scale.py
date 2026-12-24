"""园区智营罗盘（ParkOps Agent）简历级全量业务数据扩容生成器（幂等 + 确定性 + 批量入库）。

对齐目标规模（纯核心业务表合计 12,316 条）：
- 楼宇 buildings: 16 栋（A1~A4, B1~B4, C1~C4, D1~D4）
- 空间单元 units: 640 个（含原有 48 个核心单元，出租率约 79%，空置约 134 套）
- 入驻企业 tenants: 136 家（含原有 32 家核心企业）
- 招商需求线索 leads: 1,200 条（含原有 12 条核心线索）
- 招商跟进任务 leasing_followup_tasks: 1,800 条（含原有 4 条）
- 企业服务工单 service_tickets: 8,500 条（含原有 18 条，覆盖近 24 个月全生命周期）
- Policy RAG 文档 policy_documents: 24 份（含原有 10 份核心文档）
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Building,
    Lead,
    LeasingFollowupTask,
    PolicyDocument,
    ServiceTicket,
    Tenant,
    Unit,
)

TARGET_COUNTS = {
    "buildings": 16,
    "units": 640,
    "tenants": 136,
    "leads": 1200,
    "leasing_tasks": 1800,
    "tickets": 8500,
    "policies": 24,
}

EXTRA_BUILDINGS: list[dict] = [
    {
        "code": "A3",
        "name": "星河算法创新楼 A3 栋",
        "building_type": "研发办公",
        "total_floors": 16,
        "standard_floor_height_m": 4.2,
        "floor_load_kn": 3.5,
        "allowed_industries": ["人工智能", "软件信息", "大模型研发", "数字经济", "大数据"],
        "property_fee_per_sqm": 18.5,
        "base_rent_floor": 79.0,
        "address": "星河大道 188 号 A3 栋",
        "amenities": ["双回路供电", "万兆算力专线", "共享会议层", "智慧食堂"],
    },
    {
        "code": "A4",
        "name": "开源软件生态楼 A4 栋",
        "building_type": "研发办公",
        "total_floors": 14,
        "standard_floor_height_m": 4.2,
        "floor_load_kn": 3.5,
        "allowed_industries": ["软件信息", "云计算", "大数据", "科技服务", "工业软件"],
        "property_fee_per_sqm": 18.0,
        "base_rent_floor": 76.0,
        "address": "星河大道 188 号 A4 栋",
        "amenities": ["高速梯控", "24h 独立空调计量", "开发者路演空间", "地下充电车库"],
    },
    {
        "code": "B3",
        "name": "精密传感中试楼 B3 栋",
        "building_type": "轻型研发中试",
        "total_floors": 8,
        "standard_floor_height_m": 5.4,
        "floor_load_kn": 7.5,
        "allowed_industries": ["光电传感", "集成电路", "物联网硬件", "精密仪器", "新能源"],
        "property_fee_per_sqm": 15.0,
        "base_rent_floor": 63.0,
        "address": "星河大道 188 号 B3 栋",
        "amenities": ["2.5吨货梯", "防静电洁净地坪", "独立新风排风", "研发实验室上下水"],
    },
    {
        "code": "B4",
        "name": "高端装备智造中心 B4 栋",
        "building_type": "智能制造厂房",
        "total_floors": 6,
        "standard_floor_height_m": 6.8,
        "floor_load_kn": 14.0,
        "allowed_industries": ["智能装备", "机器人", "低空经济", "新能源", "高端制造"],
        "property_fee_per_sqm": 12.5,
        "base_rent_floor": 53.0,
        "address": "星河大道 188 号 B4 栋",
        "amenities": ["5吨工业货梯", "独立卸货平台", "高配工业电力", "重型金刚砂地坪"],
    },
    {
        "code": "C2",
        "name": "星河湖畔独栋总部 C2 座",
        "building_type": "独栋总部",
        "total_floors": 6,
        "standard_floor_height_m": 4.8,
        "floor_load_kn": 5.0,
        "allowed_industries": ["人工智能", "企业总部", "集成电路", "新能源", "数字经济"],
        "property_fee_per_sqm": 22.0,
        "base_rent_floor": 94.0,
        "address": "星河湖畔路 66 号 C2 座",
        "amenities": ["企业冠名权", "独立大堂", "屋顶花园", "专属VIP车位"],
    },
    {
        "code": "C3",
        "name": "星河产业加速器 C3 栋",
        "building_type": "研发办公",
        "total_floors": 10,
        "standard_floor_height_m": 4.4,
        "floor_load_kn": 4.0,
        "allowed_industries": ["人工智能", "软件信息", "科技服务", "物联网硬件", "低空经济"],
        "property_fee_per_sqm": 17.0,
        "base_rent_floor": 74.0,
        "address": "星河湖畔路 66 号 C3 栋",
        "amenities": ["精装弹性工位", "投融资对接室", "共享法务财税驿站", "咖啡茶歇区"],
    },
    {
        "code": "C4",
        "name": "低空智联研发楼 C4 栋",
        "building_type": "轻型研发中试",
        "total_floors": 8,
        "standard_floor_height_m": 5.5,
        "floor_load_kn": 6.5,
        "allowed_industries": ["低空经济", "机器人", "物联网硬件", "人工智能", "新能源"],
        "property_fee_per_sqm": 16.0,
        "base_rent_floor": 68.0,
        "address": "星河湖畔路 66 号 C4 栋",
        "amenities": ["楼顶无人机测试坪", "2吨货梯", "电磁屏蔽测试间", "高配电力"],
    },
    {
        "code": "D2",
        "name": "精准医疗创新港 D2 栋",
        "building_type": "生物医药研发",
        "total_floors": 8,
        "standard_floor_height_m": 4.8,
        "floor_load_kn": 5.0,
        "allowed_industries": ["生物医药", "医疗器械", "精准检测", "合成生物"],
        "property_fee_per_sqm": 20.0,
        "base_rent_floor": 83.0,
        "address": "星河东路 99 号 D2 栋",
        "amenities": ["洁净室预留", "实验废水预处理", "双回路应急供电", "冷链物流通道"],
    },
    {
        "code": "D3",
        "name": "先进新材料实验室 D3 栋",
        "building_type": "轻型研发中试",
        "total_floors": 7,
        "standard_floor_height_m": 5.2,
        "floor_load_kn": 8.0,
        "allowed_industries": ["新材料", "新能源", "光电传感", "集成电路", "精密仪器"],
        "property_fee_per_sqm": 16.5,
        "base_rent_floor": 66.0,
        "address": "星河东路 99 号 D3 栋",
        "amenities": ["耐腐蚀通风橱井道", "纯水制备机房", "危化品规范暂存区", "货梯直达"],
    },
    {
        "code": "D4",
        "name": "绿色低碳能源中心 D4 栋",
        "building_type": "智能制造厂房",
        "total_floors": 6,
        "standard_floor_height_m": 6.2,
        "floor_load_kn": 12.0,
        "allowed_industries": ["新能源", "储能装备", "智能装备", "新材料", "环保科技"],
        "property_fee_per_sqm": 13.0,
        "base_rent_floor": 54.0,
        "address": "星河东路 99 号 D4 栋",
        "amenities": ["屋顶分布式光伏", "储能并网测试区", "3吨货梯", "独立装卸月台"],
    },
]

EXTRA_POLICIES: list[dict] = [
    {
        "policy_code": "POL-2026-05",
        "title": "2026 年星河智谷人工智能算力券与大模型备案专项补贴办法",
        "doc_type": "产业扶持政策",
        "category": "算力补贴",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["人工智能", "软件信息", "大模型研发", "大数据"],
        "applicable_qualifications": ["高新技术企业", "专精特新"],
        "applicable_building_types": ["研发办公", "独栋总部"],
        "max_subsidy_amount": 100.0,
        "subsidy_rate": 0.35,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2027, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-05_算力券与大模型备案补贴.md",
        "content": (
            "# 第一章 算力券发放标准\n"
            "在园人工智能与大数据企业租用公共智算中心算力，按实际支出 35% 发放算力券补贴，单家企业年度最高 100 万元。\n\n"
            "# 第二章 模型备案奖励\n"
            "通过国家网信办生成式人工智能服务备案的企业，一次性给予 50 万元研发合规奖励。"
        ),
    },
    {
        "policy_code": "POL-2026-06",
        "title": "2026 年集成电路与光电传感流片及中试平台使用资助细则",
        "doc_type": "产业扶持政策",
        "category": "研发资助",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["集成电路", "光电传感", "物联网硬件"],
        "applicable_qualifications": ["高新技术企业", "专精特新"],
        "applicable_building_types": ["轻型研发中试", "研发办公"],
        "max_subsidy_amount": 150.0,
        "subsidy_rate": 0.4,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2027, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-06_流片与中试资助细则.md",
        "content": (
            "# 第一章 首次工程流片补贴\n"
            "集成电路设计企业开展 MPW 或首次工程流片，按流片费用的 40% 给予补贴，单项目上限 150 万元。\n\n"
            "# 第二章 中试检测开放补贴\n"
            "使用园区公共中试线及可靠性检测实验室，给予检测服务费 30% 减免。"
        ),
    },
    {
        "policy_code": "POL-2026-07",
        "title": "2026 年低空经济与无人机适航认证及场景示范扶持办法",
        "doc_type": "产业扶持政策",
        "category": "专项扶持",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["低空经济", "机器人", "智能装备"],
        "applicable_qualifications": ["高新技术企业"],
        "applicable_building_types": ["轻型研发中试", "智能制造厂房"],
        "max_subsidy_amount": 80.0,
        "subsidy_rate": 0.25,
        "effective_date": date(2026, 2, 1),
        "expiry_date": date(2028, 1, 31),
        "status": "active",
        "source_filename": "POL-2026-07_低空经济扶持办法.md",
        "content": (
            "# 第一章 适航取证奖励\n"
            "获得民航部门型号合格证（TC）或生产许可证（PC）的低空装备企业，给予最高 80 万元一次性奖励。\n\n"
            "# 第二章 园区试飞场地免租\n"
            "C4 栋楼顶低空测试坪向在园低空经济企业免费预约开放。"
        ),
    },
    {
        "policy_code": "POL-2026-08",
        "title": "2026 年绿色低碳园区节能改造与光伏储能示范补贴办法",
        "doc_type": "产业扶持政策",
        "category": "绿色低碳",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["新能源", "储能装备", "新材料", "全行业"],
        "applicable_qualifications": [],
        "applicable_building_types": ["智能制造厂房", "轻型研发中试"],
        "max_subsidy_amount": 50.0,
        "subsidy_rate": 0.2,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2027, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-08_绿色低碳补贴办法.md",
        "content": (
            "# 第一章 节能设备升级补贴\n"
            "企业实施空压机变频改造、余热回收或储能配建并经节能验收，按投资额 20% 补贴，最高 50 万元。"
        ),
    },
    {
        "policy_code": "POL-2026-09",
        "title": "2026 年在园企业海外参展与国际专利 PCT 申请资助办法",
        "doc_type": "产业扶持政策",
        "category": "出海与知产",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["全行业"],
        "applicable_qualifications": ["高新技术企业", "专精特新"],
        "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
        "max_subsidy_amount": 30.0,
        "subsidy_rate": 0.5,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2027, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-09_海外参展与PCT资助.md",
        "content": (
            "# 第一章 海外重点展会展位费资助\n"
            "企业参加境外知名科技与工业展会，按展位费 50% 补贴，单次上限 10 万元，年度最高 30 万元。\n\n"
            "# 第二章 国际专利资助\n"
            "每件授权欧美日发明专利给予 3 万元知识产权保护奖励。"
        ),
    },
    {
        "policy_code": "POL-2026-10",
        "title": "2026 年在园青年人才公寓配租与通勤班车保障实施细则",
        "doc_type": "产业扶持政策",
        "category": "人才保障",
        "visibility": "public",
        "version": "v2026.2",
        "applicable_industries": ["全行业"],
        "applicable_qualifications": [],
        "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
        "max_subsidy_amount": 20.0,
        "subsidy_rate": 0.3,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2028, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-10_人才公寓配租细则.md",
        "content": (
            "# 第一章 人才公寓配额与折扣\n"
            "在园企业新入职本科及以上研发人员可申请园区人才公寓，享受市场租金 7 折优惠，最长享受 36 个月。"
        ),
    },
    {
        "policy_code": "POL-2026-11",
        "title": "2026 年生物医药洁净实验室建设与临床前检测补贴政策",
        "doc_type": "产业扶持政策",
        "category": "生物医药",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["生物医药", "医疗器械", "精准检测"],
        "applicable_qualifications": ["高新技术企业"],
        "applicable_building_types": ["生物医药研发"],
        "max_subsidy_amount": 120.0,
        "subsidy_rate": 0.3,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2027, 12, 31),
        "status": "active",
        "source_filename": "POL-2026-11_生物医药洁净室补贴.md",
        "content": (
            "# 第一章 洁净室装修改造补贴\n"
            "入驻 D1/D2 栋建设万级或千级洁净实验室的企业，按合规净化工程投入的 30% 给予补贴，最高 120 万元。"
        ),
    },
    {
        "policy_code": "SOP-2026-03",
        "title": "园区共享路演厅、多功能会议中心预约与音视频保障规范",
        "doc_type": "企业服务 SOP",
        "category": "共享设施",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["全行业"],
        "applicable_qualifications": [],
        "applicable_building_types": ["研发办公", "独栋总部"],
        "max_subsidy_amount": 0.0,
        "subsidy_rate": 0.0,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2029, 12, 31),
        "status": "active",
        "source_filename": "SOP-2026-03_会议路演预约规范.md",
        "content": (
            "# 第一章 免费预约权益\n"
            "在园企业每月享有 2 次免费使用共享中型会议室及每季度 1 次 A1 栋路演大厅使用权，需提前 3 个工作日提交企服工单预约。"
        ),
    },
    {
        "policy_code": "SOP-2026-04",
        "title": "园区地下车库月卡办理、访客临停与新能源充电桩管理规定",
        "doc_type": "企业服务 SOP",
        "category": "停车交通",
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
        "source_filename": "SOP-2026-04_停车与充电管理规定.md",
        "content": (
            "# 第一章 月卡配额标准\n"
            "按每承租 150 平方米配发 1 张地下固定/非固定月卡，月卡费用 350 元/月；快充车位禁止充满后长时间占位。"
        ),
    },
    {
        "policy_code": "SOP-2026-05",
        "title": "园区实验室危化品暂存、实验废水排放与环保合规安全指南",
        "doc_type": "企业服务 SOP",
        "category": "环保安全",
        "visibility": "public",
        "version": "v2026.2",
        "applicable_industries": ["生物医药", "医疗器械", "新材料", "光电传感"],
        "applicable_qualifications": [],
        "applicable_building_types": ["生物医药研发", "轻型研发中试"],
        "max_subsidy_amount": 0.0,
        "subsidy_rate": 0.0,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2029, 12, 31),
        "status": "active",
        "source_filename": "SOP-2026-05_实验室环保安全指南.md",
        "content": (
            "# 第一章 危化品双人双锁管理\n"
            "D1/D2/D3 栋涉及试剂使用的企业须建立危化品台账并接入园区统一废水预处理设施，严禁向生活下水道倾倒有机溶剂。"
        ),
    },
    {
        "policy_code": "SOP-2026-06",
        "title": "园区节假日加班中央空调加时供应与大功率设备临时用电审批指引",
        "doc_type": "企业服务 SOP",
        "category": "能源保障",
        "visibility": "public",
        "version": "v2026.1",
        "applicable_industries": ["全行业"],
        "applicable_qualifications": [],
        "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房"],
        "max_subsidy_amount": 0.0,
        "subsidy_rate": 0.0,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2029, 12, 31),
        "status": "active",
        "source_filename": "SOP-2026-06_空调加时与临时用电.md",
        "content": (
            "# 第一章 空调加时申请\n"
            "工作日 19:00 后及周末需中央空调加时供应的企业，须至少提前 4 小时通过工单系统预约，按独立计量收费。"
        ),
    },
    {
        "policy_code": "LEA-2026-02",
        "title": "园区在园企业扩租优先选址、跨楼宇换租与续约激励办法",
        "doc_type": "租赁规范",
        "category": "续约扩租",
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
        "source_filename": "LEA-2026-02_扩租与续约激励办法.md",
        "content": (
            "# 第一章 扩租优先权与免违约换租\n"
            "在园企业因业务增长需扩大租赁面积超过 50% 的，可免违约金跨楼宇换租更大单元，并享受 1 个月搬迁免租过渡期。"
        ),
    },
    {
        "policy_code": "POL-2022-77",
        "title": "【已废止】2022 年园区初创企业办公工位全额免租试行办法",
        "doc_type": "产业扶持政策",
        "category": "租金补贴",
        "visibility": "public",
        "version": "v2022.1",
        "applicable_industries": ["人工智能", "软件信息"],
        "applicable_qualifications": [],
        "applicable_building_types": ["研发办公"],
        "max_subsidy_amount": 15.0,
        "subsidy_rate": 1.0,
        "effective_date": date(2022, 1, 1),
        "expiry_date": date(2022, 12, 31),
        "status": "expired",
        "source_filename": "POL-2022-77_已废止工位免租办法.md",
        "content": "该办法已于 2022 年底到期自动废止，新入驻企业请以 2026 年现行扶持办法为准。",
    },
    {
        "policy_code": "INT-2026-02",
        "title": "【内部】2026 年度园区大客户续约保底价与空置超 90 天去化激励政策",
        "doc_type": "招商资料",
        "category": "内部招商政策",
        "visibility": "internal",
        "version": "v2026.2",
        "applicable_industries": ["全行业"],
        "applicable_qualifications": [],
        "applicable_building_types": ["研发办公", "轻型研发中试", "智能制造厂房", "独栋总部", "生物医药研发"],
        "max_subsidy_amount": 0.0,
        "subsidy_rate": 0.0,
        "effective_date": date(2026, 1, 1),
        "expiry_date": date(2028, 12, 31),
        "status": "active",
        "source_filename": "INT-2026-02_大客户续约与长空置去化内部激励.md",
        "content": (
            "# 内部去化激励细则（仅限园区总经理与招商团队查阅）\n"
            "1. 空置超过 90 天的大面积单元（>=800㎡），经总经理批准可给予最高 3 个月阶梯免租期；\n"
            "2. 年纳税额超过 300 万元的重点在园企业续约 3 年以上，租金涨幅锁定不超过 3%。"
        ),
    },
]

_COMPANY_PREFIXES = [
    "中科", "星瀚", "启明", "深蓝", "智联", "云图", "光年", "博睿", "恒远", "锐思",
    "天行", "昆仑", "极光", "华创", "拓维", "凌云", "海纳", "精微", "弘毅", "领创",
    "兆芯", "数帆", "清源", "明德", "新纪元", "卓远", "盛景", "万象", "思源", "飞跃",
    "赛博", "汇智", "格物", "致远", "青云", "紫光", "鸿蒙", "蓝海", "鼎新", "睿达",
]

_COMPANY_CORES = [
    ("人工智能", "大模型智能", ["高新技术企业", "专精特新"]),
    ("软件信息", "云原生软件", ["高新技术企业", "双软认证"]),
    ("集成电路", "微电子芯片", ["高新技术企业", "专精特新小巨人"]),
    ("智能装备", "精密智造装备", ["专精特新", "高新技术企业"]),
    ("生物医药", "创新生物医药", ["高新技术企业", "创新型中小企业"]),
    ("新能源", "储能新能源", ["高新技术企业", "专精特新"]),
    ("光电传感", "光电传感技术", ["专精特新", "高新技术企业"]),
    ("低空经济", "低空智联航空", ["科技型中小企业", "高新技术企业"]),
    ("大数据", "数据智能科技", ["高新技术企业", "软件企业"]),
    ("新材料", "先进功能材料", ["专精特新", "高新技术企业"]),
]

_SURNAMES = list("王李张刘陈杨赵黄周吴徐孙胡朱高林何郭马罗梁宋郑谢韩唐冯于董萧程曹袁邓许傅沈曾彭吕")
_GIVEN_NAMES = [
    "明远", "志强", "嘉伟", "思琪", "雨桐", "建国", "博文", "静宜", "浩然", "文涛",
    "欣怡", "俊杰", "子涵", "宇航", "清雅", "天成", "振华", "晓东", "婉清", "景明",
]

_REPAIR_TEMPLATES = [
    ("暖通空调", "中央空调风机盘管不制冷排查", "办公区局部出风口温度偏高，需物业暖通组现场排查阀体与滤网。", "张师傅", "暖通空调组", 24),
    ("暖通空调", "会议室新风系统风压不足检修", "大型会议期间新风换气效率下降，申请检测风阀开度及滤网状态。", "张师傅", "暖通空调组", 24),
    ("强弱电", "办公区强电配电箱空气开关跳闸", "工位插座回路偶发跳闸，申请物业供配电组检测负载与漏保开关。", "李师傅", "供配电组", 12),
    ("强弱电", "公共走廊与茶水间LED照明闪烁更换", "走廊顶部照明灯具频闪，申请物业电工上门更换镇流器。", "李师傅", "供配电组", 24),
    ("给排水消防", "公共茶水间下水主管道排水缓慢疏通", "茶水间水池排水不畅，申请物业综合维修组疏通检修。", "王师傅", "给排水消防组", 24),
    ("门禁电梯", "楼层人脸门禁闸机识别延迟校准", "早高峰员工通行门禁识别偏慢，申请弱电工程师现场校准。", "李师傅", "供配电组", 24),
]

_POLICY_TEMPLATES = [
    ("租金补贴申请", "高新技术企业年度租金补贴资格初审", "企业提交高新证书与本年度租赁缴费凭证，申请按现行办法核定租金补贴。", "周清雅", "企业服务组", 48),
    ("研发资助申请", "专精特新及算力券专项补贴申报辅导", "预约企服专员复核研发费用专项审计报告与算力采购发票清单。", "周清雅", "企业服务组", 48),
    ("人才激励申请", "研发骨干人才公寓与租房补贴批量申报", "提交本季度新入职硕士及以上研发人员名册，申请人才公寓折扣配额。", "周清雅", "企业服务组", 48),
    ("知产与出海资助", "海外参展展位费及PCT国际专利资助初审", "提交境外参展合同及专利授权证书，申请年度出海知产专项资助。", "周清雅", "企业服务组", 48),
]

_REQUEST_TEMPLATES = [
    ("门禁车位", "新入职研发员工门禁权限与地库月卡办理", "申请为本月新入职工程师批量开通楼宇梯控及地下车库月卡。", "周清雅", "企业服务组", 24),
    ("会议场地", "预约共享路演大厅举办产品生态发布会", "申请使用A1栋共享路演厅半天并协助调试大屏与无线话筒。", "周清雅", "企业服务组", 24),
    ("政务代办", "工商经营范围变更与场地使用证明开具", "企业新增研发业务范围，申请园区运营中心出具标准场地证明。", "周清雅", "企业服务组", 24),
    ("空调加时", "周末核心版本上线申请中央空调加时供应", "研发团队周六加班，申请开通所在单元9:00-20:00中央空调计量供应。", "张师傅", "暖通空调组", 24),
    ("网络专线", "弱电井千兆备份专线穿线入户配合", "运营商入场铺设备份光纤，需物业弱电工程师配合开启竖井门禁。", "李师傅", "供配电组", 24),
]

_DEFAULT_SCOPE = [
    "中央空调与风机盘管维修",
    "公共区域及标准强弱电线路检修",
    "给排水主管道与卫生间设施维修",
    "公共电梯、门禁梯控及消防设施维护",
]

_DEFAULT_EXCLUDED = [
    "企业自购办公电脑与打印机",
    "企业自建机房服务器与网络交换设备",
    "企业专属生产加工产线设备",
]


def seed_full_scale_expansion(session: Session) -> dict[str, int]:
    """幂等增量扩容至简历级 12,316 条核心业务数据（16楼 / 640空间 / 136企业 / 1200线索 / 1800任务 / 8500工单 / 24政策）。"""
    added = {k: 0 for k in TARGET_COUNTS}

    # 快速幂等短路：所有核心表都已达到目标行数时直接毫秒级返回
    current_totals = {
        "buildings": session.scalar(select(func.count(Building.id))) or 0,
        "units": session.scalar(select(func.count(Unit.id))) or 0,
        "tenants": session.scalar(select(func.count(Tenant.id))) or 0,
        "leads": session.scalar(select(func.count(Lead.id))) or 0,
        "leasing_tasks": session.scalar(select(func.count(LeasingFollowupTask.id))) or 0,
        "tickets": session.scalar(select(func.count(ServiceTicket.id))) or 0,
        "policies": session.scalar(select(func.count(PolicyDocument.id))) or 0,
    }
    if all(current_totals[k] >= TARGET_COUNTS[k] for k in TARGET_COUNTS):
        return added

    rng = random.Random(20261224)
    today = date.today()
    now = datetime.now(timezone.utc)

    # 1. 补齐至 16 栋楼宇
    existing_buildings = {b.code: b for b in session.scalars(select(Building)).all()}
    for spec in EXTRA_BUILDINGS:
        if len(existing_buildings) >= TARGET_COUNTS["buildings"]:
            break
        if spec["code"] not in existing_buildings:
            b = Building(**spec)
            session.add(b)
            existing_buildings[spec["code"]] = b
            added["buildings"] += 1
    session.flush()
    all_buildings = sorted(existing_buildings.values(), key=lambda x: x.code)

    # 2. 补齐至 640 个空间单元（整体出租率 ~79%，空置 ~134 套，含 65+ 空置 >30 天）
    existing_unit_codes = set(session.scalars(select(Unit.unit_code)).all())
    needed_units = max(0, TARGET_COUNTS["units"] - len(existing_unit_codes))
    new_units: list[Unit] = []
    if needed_units > 0:
        per_building_cursor: dict[str, int] = {b.code: 1 for b in all_buildings}
        created = 0
        idx = 0
        while created < needed_units:
            b = all_buildings[idx % len(all_buildings)]
            idx += 1
            seq = per_building_cursor[b.code]
            per_building_cursor[b.code] = seq + 1
            floor = ((seq - 1) % b.total_floors) + 1
            room = ((seq - 1) // b.total_floors) + 1
            ucode = f"{b.code}-{floor:02d}{room:02d}"
            while ucode in existing_unit_codes:
                room += 1
                ucode = f"{b.code}-{floor:02d}{room:02d}"
            existing_unit_codes.add(ucode)

            # 约 79% 已出租，19% 空置可租，2% 已预留
            roll = rng.random()
            if roll < 0.79:
                st = "leased"
                vacant_days = 0
            elif roll < 0.98:
                st = "available"
                vacant_days = rng.choice([12, 18, 25, 34, 42, 51, 64, 78, 92, 110])
            else:
                st = "reserved"
                vacant_days = rng.randint(5, 22)

            if b.building_type == "智能制造厂房":
                area = float(rng.choice([480, 620, 760, 880, 1050, 1280]))
            elif b.building_type == "独栋总部":
                area = float(rng.choice([980, 1200, 1450, 1680, 2000]))
            elif b.building_type == "轻型研发中试":
                area = float(rng.choice([380, 460, 540, 660, 780, 900]))
            else:
                area = float(rng.choice([260, 340, 420, 520, 600, 720, 860]))

            floor_rent = round(b.base_rent_floor + rng.choice([0.0, 2.0, 4.0]), 1)
            list_rent = round(floor_rent + rng.choice([8.0, 10.0, 12.0, 14.0]), 1)
            tags = [b.building_type, "精装可入驻" if st == "available" else "在租运营中"]
            if vacant_days > 30:
                tags.append("重点去化房源")

            new_units.append(
                Unit(
                    building_id=b.id,
                    unit_code=ucode,
                    floor=floor,
                    area_sqm=area,
                    floor_height_m=b.standard_floor_height_m,
                    load_kn=b.floor_load_kn,
                    list_rent_per_sqm=list_rent,
                    floor_rent_per_sqm=floor_rent,
                    status=st,
                    vacant_days=vacant_days,
                    tags=tags,
                )
            )
            created += 1
        session.add_all(new_units)
        session.flush()
        added["units"] = len(new_units)

    all_units = session.scalars(select(Unit)).all()
    building_by_id = {b.id: b for b in all_buildings}
    leased_units = [u for u in all_units if u.status == "leased"]
    available_units = [u for u in all_units if u.status == "available"]

    # 3. 补齐至 136 家入驻企业
    existing_tenants = session.scalars(select(Tenant)).all()
    existing_tenant_names = {t.company_name for t in existing_tenants}
    bound_unit_ids = {t.unit_id for t in existing_tenants}
    free_leased_units = [u for u in leased_units if u.id not in bound_unit_ids]
    needed_tenants = max(0, TARGET_COUNTS["tenants"] - len(existing_tenant_names))
    new_tenants: list[Tenant] = []
    if needed_tenants > 0:
        for i in range(needed_tenants):
            prefix = _COMPANY_PREFIXES[i % len(_COMPANY_PREFIXES)]
            ind, core, quals = _COMPANY_CORES[(i // len(_COMPANY_PREFIXES) + i) % len(_COMPANY_CORES)]
            suffix_tag = "" if i < len(_COMPANY_PREFIXES) else f"{(i // len(_COMPANY_PREFIXES)) + 1}期"
            cname = f"{prefix}{core}{suffix_tag}有限公司"
            salt = 2
            while cname in existing_tenant_names:
                cname = f"{prefix}{core}{salt}号科技有限公司"
                salt += 1
            existing_tenant_names.add(cname)

            u = free_leased_units[i % len(free_leased_units)] if free_leased_units else leased_units[i % len(leased_units)]
            b = building_by_id[u.building_id]
            headcount = rng.randint(18, 220)
            revenue = round(rng.uniform(1200.0, 28000.0), 1)
            tax = round(revenue * rng.uniform(0.035, 0.085), 1)
            start_offset = rng.randint(60, 720)
            lease_start = today - timedelta(days=start_offset)
            lease_end = lease_start + timedelta(days=rng.choice([730, 1095, 1460]))
            monthly_rent = round(u.area_sqm * (u.list_rent_per_sqm - rng.choice([2.0, 4.0, 6.0])), 2)
            prop_fee = round(u.area_sqm * b.property_fee_per_sqm, 2)
            contact = rng.choice(_SURNAMES) + rng.choice(_GIVEN_NAMES)
            phone = f"13{rng.randint(5, 9)}{rng.randint(10000000, 99999999)}"
            tier = "头部标杆" if revenue >= 15000 else ("专精特新" if revenue >= 5000 else "高成长型")

            new_tenants.append(
                Tenant(
                    company_name=cname,
                    industry=ind,
                    qualifications=quals,
                    enterprise_tier=tier,
                    contact_name=contact,
                    contact_phone=phone,
                    headcount=headcount,
                    annual_revenue_wan=revenue,
                    tax_contribution_wan=tax,
                    unit_id=u.id,
                    lease_start_date=lease_start,
                    lease_end_date=lease_end,
                    monthly_rent=monthly_rent,
                    property_fee_monthly=prop_fee,
                    property_service_scope=_DEFAULT_SCOPE,
                    property_service_excluded=_DEFAULT_EXCLUDED,
                    expansion_signal=(i % 5 == 0),
                    expansion_note="研发团队扩张，预计半年内需增租相邻楼层" if i % 5 == 0 else "",
                    status="active",
                )
            )
        session.add_all(new_tenants)
        session.flush()
        added["tenants"] = len(new_tenants)

    all_tenants = session.scalars(select(Tenant)).all()
    unit_by_id = {u.id: u for u in all_units}

    # 4. 补齐至 24 份 Policy RAG 政策与服务规范文档
    existing_policy_codes = set(session.scalars(select(PolicyDocument.policy_code)).all())
    for spec in EXTRA_POLICIES:
        if len(existing_policy_codes) >= TARGET_COUNTS["policies"]:
            break
        if spec["policy_code"] not in existing_policy_codes:
            session.add(PolicyDocument(**spec))
            existing_policy_codes.add(spec["policy_code"])
            added["policies"] += 1
    session.flush()

    # 5. 补齐至 1,200 条企业招商需求线索
    current_leads_count = session.scalar(select(func.count(Lead.id))) or 0
    needed_leads = max(0, TARGET_COUNTS["leads"] - current_leads_count)
    if needed_leads > 0:
        lead_statuses = ["new", "contacted", "touring", "negotiating", "won", "lost"]
        lead_weights = [0.22, 0.25, 0.18, 0.14, 0.11, 0.10]
        lead_batch: list[Lead] = []
        for i in range(needed_leads):
            ind, core, quals = _COMPANY_CORES[i % len(_COMPANY_CORES)]
            prefix = _COMPANY_PREFIXES[(i * 7 + 3) % len(_COMPANY_PREFIXES)]
            cname = f"{prefix}{core}拟入驻企业{current_leads_count + i + 1:04d}"
            req_area = float(rng.choice([300, 420, 500, 600, 750, 900, 1200, 1600]))
            budget = float(rng.choice([58, 65, 72, 80, 88, 95, 102]))
            lease_months = rng.choice([24, 36, 48, 60])
            created_at = now - timedelta(days=rng.randint(1, 540), hours=rng.randint(0, 23))
            lead_batch.append(
                Lead(
                    company_name=cname,
                    industry=ind,
                    contact_name=rng.choice(_SURNAMES) + rng.choice(_GIVEN_NAMES),
                    contact_phone=f"18{rng.randint(0, 9)}{rng.randint(10000000, 99999999)}",
                    required_area_sqm=req_area,
                    budget_per_sqm=budget,
                    min_floor_height_m=4.0 if ind in ("人工智能", "软件信息", "大数据") else 5.0,
                    min_load_kn=3.5 if ind in ("人工智能", "软件信息", "大数据") else 6.0,
                    desired_lease_months=lease_months,
                    preferred_building_types=["研发办公"] if budget >= 78 else ["轻型研发中试", "智能制造厂房"],
                    qualifications=quals,
                    headcount=max(15, int(req_area / 12)),
                    expected_move_in_date=today + timedelta(days=rng.randint(15, 180)),
                    special_requirements=f"关注{ind}专项补贴及双回路供电，计划{lease_months}个月长租。",
                    status=rng.choices(lead_statuses, weights=lead_weights, k=1)[0],
                    created_at=created_at,
                    updated_at=created_at,
                )
            )
        session.add_all(lead_batch)
        session.flush()
        added["leads"] = len(lead_batch)

    all_leads = session.scalars(select(Lead).order_by(Lead.id.asc())).all()

    # 6. 补齐至 1,800 条招商跟进任务
    existing_task_nos = set(session.scalars(select(LeasingFollowupTask.task_no)).all())
    needed_tasks = max(0, TARGET_COUNTS["leasing_tasks"] - len(existing_task_nos))
    if needed_tasks > 0:
        task_statuses = ["completed", "scheduled", "followed_up", "cancelled"]
        task_weights = [0.62, 0.22, 0.12, 0.04]
        assignees = ["陈明远", "林思远", "周悦", "郑凯"]
        candidate_units = available_units if available_units else all_units
        task_batch: list[LeasingFollowupTask] = []
        seq = len(existing_task_nos) + 1
        for i in range(needed_tasks):
            tno = f"LT-2026-{seq:05d}"
            while tno in existing_task_nos:
                seq += 1
                tno = f"LT-2026-{seq:05d}"
            existing_task_nos.add(tno)
            seq += 1

            ld = all_leads[i % len(all_leads)]
            u = candidate_units[i % len(candidate_units)]
            day_delta = rng.randint(-360, 14)
            f_dt = today + timedelta(days=day_delta)
            created_at = now - timedelta(days=max(0, -day_delta + 1), hours=rng.randint(0, 20))
            task_batch.append(
                LeasingFollowupTask(
                    task_no=tno,
                    lead_id=ld.id,
                    company_name=ld.company_name,
                    unit_code=u.unit_code,
                    followup_time=f"{f_dt} {rng.choice(['09:30', '10:30', '14:00', '15:30', '16:30'])}",
                    assignee_name=rng.choice(assignees),
                    proposed_rent_per_sqm=round(max(u.floor_rent_per_sqm, u.list_rent_per_sqm - rng.choice([0.0, 2.0, 4.0])), 1),
                    lease_months=ld.desired_lease_months,
                    free_months=rng.choice([1, 2]),
                    notes=f"带看 {u.unit_code} 并核对 {ld.industry} 产业补贴与免租期测算方案。",
                    status=rng.choices(task_statuses, weights=task_weights, k=1)[0],
                    created_by="chen_leasing",
                    created_at=created_at,
                )
            )
        session.add_all(task_batch)
        session.flush()
        added["leasing_tasks"] = len(task_batch)

    # 7. 补齐至 8,500 条近 24 个月企业服务工单（活跃占比 ~2.5%，其余历史已解决/结案）
    existing_ticket_nos = set(session.scalars(select(ServiceTicket.ticket_no)).all())
    needed_tickets = max(0, TARGET_COUNTS["tickets"] - len(existing_ticket_nos))
    if needed_tickets > 0:
        ttypes = ["repair_request", "enterprise_request", "policy_application"]
        ttype_weights = [0.46, 0.34, 0.20]
        # 绝大部分历史工单已结案归档，约 2.5% 为近期在办工单（保持看板活跃工单真实合理）
        st_choices = ["closed", "resolved", "in_progress", "assigned", "open"]
        st_weights = [0.945, 0.03, 0.01, 0.008, 0.007]
        prio_choices = ["low", "medium", "high"]
        prio_weights = [0.28, 0.56, 0.16]

        seq = len(existing_ticket_nos) + 1
        chunk: list[ServiceTicket] = []
        for i in range(needed_tickets):
            year_tag = "2025" if i < needed_tickets // 2 else "2026"
            tno = f"TK-{year_tag}-{seq:05d}"
            while tno in existing_ticket_nos:
                seq += 1
                tno = f"TK-{year_tag}-{seq:05d}"
            existing_ticket_nos.add(tno)
            seq += 1

            ent = all_tenants[i % len(all_tenants)]
            ent_unit = unit_by_id.get(ent.unit_id)
            ucode = ent_unit.unit_code if ent_unit else "A1-0401"
            ttype = rng.choices(ttypes, weights=ttype_weights, k=1)[0]
            if ttype == "repair_request":
                cat, t_title, t_desc, assignee, grp, sla = rng.choice(_REPAIR_TEMPLATES)
            elif ttype == "policy_application":
                cat, t_title, t_desc, assignee, grp, sla = rng.choice(_POLICY_TEMPLATES)
            else:
                cat, t_title, t_desc, assignee, grp, sla = rng.choice(_REQUEST_TEMPLATES)

            st = rng.choices(st_choices, weights=st_weights, k=1)[0]
            days_ago = rng.randint(0, 10) if st in ("open", "assigned", "in_progress") else rng.randint(5, 720)
            created_at = now - timedelta(days=days_ago, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            eff_assignee = "" if st == "open" else assignee
            eff_group = "" if st == "open" else grp
            chunk.append(
                ServiceTicket(
                    ticket_no=tno,
                    ticket_type=ttype,
                    enterprise_id=ent.id,
                    company_name=ent.company_name,
                    unit_code=ucode,
                    category=cat,
                    title=f"{ucode} {t_title}",
                    description=t_desc,
                    priority=rng.choices(prio_choices, weights=prio_weights, k=1)[0],
                    status=st,
                    assignee_name=eff_assignee,
                    assignee_group=eff_group,
                    sla_hours=sla,
                    due_at=created_at + timedelta(hours=sla),
                    verified_in_scope=True,
                    verification_note="已核验在园企业身份及园区标准服务边界。",
                    resolution_summary="已完成现场/线上办结并经企业回访确认。" if st in ("resolved", "closed") else "",
                    created_by=ent.contact_name,
                    assigned_by="" if st == "open" else "赵建华",
                    closed_by="赵建华" if st == "closed" else "",
                    created_at=created_at,
                    updated_at=created_at + timedelta(hours=rng.randint(1, sla)),
                )
            )
            # 分批 flush 控制内存占用，2000 条一组极快
            if len(chunk) >= 2000:
                session.add_all(chunk)
                session.flush()
                added["tickets"] += len(chunk)
                chunk.clear()
        if chunk:
            session.add_all(chunk)
            session.flush()
            added["tickets"] += len(chunk)

    session.commit()
    return added
