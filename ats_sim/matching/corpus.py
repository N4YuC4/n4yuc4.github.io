"""Realistic EN/TR market job postings, separate competing CV pools, and custom JD loader."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

_SUPPORTED_LANGS: frozenset[str] = frozenset({"en", "tr"})
_REQUIRED_STRUCTURED_JD_KEYS: tuple[str, ...] = (
    "title",
    "raw_jd_text",
    "must_have_skills",
)


@dataclass
class JobPosting:
    """Structured or unstructured job description used for downstream ATS matching."""

    jd_id: str
    title: str
    lang: str
    is_structured: bool = True
    raw_jd_text: str = ""
    must_have_skills: list[str] = field(default_factory=list)
    nice_to_have_skills: list[str] = field(default_factory=list)
    boolean_queries: list[str] = field(default_factory=list)
    knockout_rules: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompetingCV:
    """Synthetic competing applicant text inside a language-specific benchmark pool."""

    cv_id: str
    lang: str
    tier: str
    text: str
    notes: str = ""


def _resolve_lang(lang: str) -> str:
    """Validate and normalize language code (`en` or `tr`)."""
    if not isinstance(lang, str):
        raise ValueError(f"Language must be a string, got {type(lang).__name__}")
    resolved = lang.strip().lower()
    if resolved not in _SUPPORTED_LANGS:
        raise ValueError(
            f"Unsupported language {lang!r}; expected one of {sorted(_SUPPORTED_LANGS)}"
        )
    return resolved


def _clone_jd(jd: JobPosting) -> JobPosting:
    """Return an isolated copy of a JobPosting so callers cannot mutate built-in data."""
    knockout_copy = {
        k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
        for k, v in jd.knockout_rules.items()
    }
    return replace(
        jd,
        must_have_skills=list(jd.must_have_skills),
        nice_to_have_skills=list(jd.nice_to_have_skills),
        boolean_queries=list(jd.boolean_queries),
        knockout_rules=knockout_copy,
    )


def _clone_cv(cv: CompetingCV) -> CompetingCV:
    """Return an isolated copy of a CompetingCV."""
    return replace(cv)


_EN_BUILTIN_JDS: tuple[JobPosting, ...] = (
    JobPosting(
        jd_id="en_junior_ml_backend",
        title="Junior ML Engineer - Backend/Serving",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "Junior ML Engineer - Backend & Model Serving\n"
            "We are hiring a Junior Machine Learning Engineer to build and operate low-latency "
            "inference APIs and production scoring pipelines for our B2B analytics platform.\n"
            "Responsibilities:\n"
            "- Design, containerize, and deploy PyTorch and scikit-learn inference services using FastAPI and Docker.\n"
            "- Maintain PostgreSQL feature tables and Redis prediction caches with strict p95 latency SLAs.\n"
            "- Write comprehensive unit and integration tests with pytest and automate builds via GitHub Actions CI/CD.\n"
            "- Collaborate with platform engineers to deploy workloads on AWS EKS (Kubernetes) and monitor service health.\n"
            "Requirements:\n"
            "- Bachelor's degree in Computer Science, Software Engineering, Data Science, or related quantitative field.\n"
            "- 1+ year of industry experience building Python backend services and production ML pipelines.\n"
            "- Strong command of Python, SQL (PostgreSQL), REST API design, FastAPI, Docker, and Git workflows.\n"
            "- Hands-on experience with PyTorch or TensorFlow, unit testing (pytest), and Linux environments.\n"
            "Preferred:\n"
            "- Exposure to Kubernetes, AWS (ECS/EKS/S3), CI/CD pipelines, ONNX Runtime, and Prometheus observability."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "FastAPI",
            "Docker",
            "PostgreSQL",
            "REST API",
            "unit testing",
            "pytest",
            "Git",
        ],
        nice_to_have_skills=[
            "Kubernetes",
            "AWS",
            "CI/CD",
            "Redis",
            "ONNX Runtime",
            "Prometheus",
        ],
        boolean_queries=[
            'Python AND (PyTorch OR TensorFlow) AND FastAPI AND Docker',
            '(Docker AND Kubernetes) AND (PostgreSQL OR SQL) AND (pytest OR "unit testing")',
            '("Machine Learning" OR ML) AND ("REST API" OR FastAPI) AND (AWS OR GCP)',
        ],
        knockout_rules={
            "min_experience_months": 12,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Hybrid / EU-UK Relocation",
        },
    ),
    JobPosting(
        jd_id="en_nlp_llm",
        title="NLP & LLM Engineer",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "NLP & LLM Engineer\n"
            "Join our Applied NLP team building enterprise retrieval, structured extraction, and domain-adapted "
            "language model workflows for legal and financial customers.\n"
            "Responsibilities:\n"
            "- Fine-tune open-weights encoder and decoder models using Hugging Face Transformers, LoRA/PEFT, and PyTorch.\n"
            "- Architect hybrid search and Retrieval-Augmented Generation (RAG) pipelines backed by Qdrant or pgvector.\n"
            "- Build automated offline evaluation harnesses tracking faithfulness, citation precision, and latency in MLflow or Weights & Biases.\n"
            "- Package serving containers with vLLM and Docker on AWS or GCP GPU clusters.\n"
            "Requirements:\n"
            "- B.S. or M.S. in Computer Science, Computational Linguistics, or equivalent engineering background.\n"
            "- 1+ year of applied experience in Natural Language Processing (NLP), Transformers, and LLM evaluation.\n"
            "- Proficiency in Python, PyTorch, SQL, Docker, and cloud deployments on AWS or GCP.\n"
            "Preferred:\n"
            "- Production experience with vLLM, Kubernetes, MLflow, Weights & Biases, LangChain, and CI/CD automation."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "Natural Language Processing",
            "Transformers",
            "RAG",
            "Docker",
            "AWS",
            "SQL",
        ],
        nice_to_have_skills=[
            "vLLM",
            "Kubernetes",
            "MLflow",
            "Weights & Biases",
            "Qdrant",
            "CI/CD",
        ],
        boolean_queries=[
            'Python AND PyTorch AND "Natural Language Processing" AND Docker',
            '(LLM OR "Large Language Model") AND (RAG OR "Retrieval Augmented Generation") AND (AWS OR GCP)',
            'Transformers AND (LoRA OR PEFT OR "fine-tuning") AND (vLLM OR MLflow OR Kubernetes)',
        ],
        knockout_rules={
            "min_experience_months": 12,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Remote (EMEA)",
        },
    ),
    JobPosting(
        jd_id="en_cv_edge_ai",
        title="Computer Vision / Edge AI Engineer",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "Computer Vision / Edge AI Engineer\n"
            "Our robotics and industrial perception group develops real-time inspection and object tracking systems "
            "deployed on NVIDIA Jetson and industrial x86/ARM hardware.\n"
            "Responsibilities:\n"
            "- Train, prune, and quantize object detection and segmentation models in PyTorch.\n"
            "- Export and optimize inference graphs via ONNX Runtime and NVIDIA TensorRT for sub-20ms frame budgets.\n"
            "- Write high-throughput C++ and Python camera capture pipelines under Linux using OpenCV and GStreamer.\n"
            "- Maintain reproducible builds with Docker, pytest, and automated CI/CD regression suites.\n"
            "Requirements:\n"
            "- Degree in Computer Engineering, Electrical Engineering, Robotics, or Computer Science.\n"
            "- 1+ year of experience deploying Computer Vision models to embedded or edge Linux devices.\n"
            "- Strong proficiency in Python, C++, OpenCV, PyTorch, ONNX Runtime, TensorRT, Linux, and Docker.\n"
            "Preferred:\n"
            "- Experience with CUDA kernels, NVIDIA DeepStream, ROS2, INT8 calibration, and CI/CD hardware-in-the-loop testing."
        ),
        must_have_skills=[
            "Python",
            "C++",
            "PyTorch",
            "OpenCV",
            "ONNX Runtime",
            "TensorRT",
            "Linux",
            "Docker",
        ],
        nice_to_have_skills=[
            "CUDA",
            "DeepStream",
            "ROS2",
            "pytest",
            "CI/CD",
            "Quantization",
        ],
        boolean_queries=[
            'Python AND "C++" AND OpenCV AND (PyTorch OR TensorFlow)',
            '("Computer Vision" OR YOLO) AND ("ONNX Runtime" OR ONNX OR TensorRT) AND Linux',
            '("Edge AI" OR embedded) AND (Quantization OR TensorRT) AND Docker',
        ],
        knockout_rules={
            "min_experience_months": 12,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Hybrid (Munich or Remote EU)",
        },
    ),
    JobPosting(
        jd_id="en_applied_ai_new_grad",
        title="Applied AI Research Engineer - New Grad",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "Applied AI Research Engineer - New Grad\n"
            "We are looking for recent B.S./M.S. graduates who want to bridge reproducible machine learning research "
            "and production experimentation across multimodal retrieval, classification, and model compression.\n"
            "Responsibilities:\n"
            "- Reproduce and adapt state-of-the-art architectures in PyTorch and Hugging Face Transformers.\n"
            "- Run controlled ablation studies, track hyperparameters and artifacts with MLflow or Weights & Biases, "
            "and document quantitative error analysis.\n"
            "- Deliver clean, unit-tested Python modules (pytest) packaged in Docker for internal evaluation clusters.\n"
            "Requirements:\n"
            "- B.S. or M.S. degree in CS, AI, Statistics, Information Systems, or related technical discipline.\n"
            "- At least 6 months of combined research assistantship, lab, or industry ML internship experience.\n"
            "- Solid foundations in Python, PyTorch, scikit-learn, Linux, Git, and unit testing.\n"
            "Preferred:\n"
            "- Peer-reviewed publication or open-source benchmark contribution, Weights & Biases, MLflow, CUDA, and Docker."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "Scikit-learn",
            "Transformers",
            "Linux",
            "Git",
            "unit testing",
        ],
        nice_to_have_skills=[
            "MLflow",
            "Weights & Biases",
            "Docker",
            "Hugging Face",
            "RAG",
            "CUDA",
        ],
        boolean_queries=[
            'Python AND PyTorch AND ("Machine Learning" OR "Deep Learning") AND Git',
            '(Transformers OR "Computer Vision" OR NLP) AND (publication OR paper OR benchmark)',
            'Python AND (pytest OR "unit testing") AND (MLflow OR "Weights & Biases")',
        ],
        knockout_rules={
            "min_experience_months": 6,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Hybrid / Relocation Supported",
        },
    ),
    JobPosting(
        jd_id="en_mlops_cloud_ai",
        title="MLOps & Cloud AI Engineer",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "MLOps & Cloud AI Engineer\n"
            "Our AI Infrastructure team builds self-service training, experiment tracking, model registry, and "
            "autoscaling inference infrastructure across multi-cloud environments.\n"
            "Responsibilities:\n"
            "- Provision GPU node pools, artifact buckets, and Kubernetes inference clusters using Terraform on AWS and GCP.\n"
            "- Operate MLflow model registry, feature store ingestion pipelines, and CI/CD deployment gates (GitHub Actions).\n"
            "- Build containerized FastAPI / Triton model serving endpoints with Prometheus/Grafana telemetry.\n"
            "- Enforce automated validation, pytest smoke suites, and rollback automation on every model release.\n"
            "Requirements:\n"
            "- Bachelor's degree in Computer Science, Cloud Engineering, or equivalent practical experience.\n"
            "- 18+ months of experience in MLOps, platform engineering, or production ML infrastructure.\n"
            "- Deep expertise in Python, Docker, Kubernetes, AWS or GCP, Terraform, CI/CD, MLflow, and Linux/Bash.\n"
            "Preferred:\n"
            "- Experience with Prometheus, Grafana, Airflow, Ray, GPU scheduling, and PyTorch distributed training."
        ),
        must_have_skills=[
            "Python",
            "Docker",
            "Kubernetes",
            "AWS",
            "CI/CD",
            "MLflow",
            "Terraform",
            "Linux",
        ],
        nice_to_have_skills=[
            "GCP",
            "FastAPI",
            "Prometheus",
            "Grafana",
            "Airflow",
            "pytest",
        ],
        boolean_queries=[
            'Python AND Docker AND Kubernetes AND (AWS OR GCP)',
            '("CI/CD" OR "GitHub Actions") AND Terraform AND MLflow',
            '(FastAPI OR "model serving") AND (Prometheus OR Grafana) AND Linux',
        ],
        knockout_rules={
            "min_experience_months": 18,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Remote",
        },
    ),
    JobPosting(
        jd_id="en_graduate_swe_ai",
        title="Graduate Software & AI Engineer",
        lang="en",
        is_structured=True,
        raw_jd_text=(
            "Graduate Software & AI Engineer\n"
            "Our Enterprise Engineering Graduate Program places early-career engineers into product squads shipping "
            "reliable backend microservices integrated with applied AI features.\n"
            "Responsibilities:\n"
            "- Build and maintain production REST APIs in Python (FastAPI) or Java backed by PostgreSQL.\n"
            "- Integrate vetted ML/LLM capabilities behind strict schema validation, rate limits, and fallback handling.\n"
            "- Uphold engineering quality with automated pytest unit tests, code reviews, Docker builds, and CI/CD checks.\n"
            "Requirements:\n"
            "- Bachelor's or Master's degree in Computer Science, Software Engineering, or Information Systems.\n"
            "- Minimum 6 months of software engineering or applied AI internship/co-op experience.\n"
            "- Strong proficiency in Python, SQL (PostgreSQL), REST APIs, Git, Docker, unit testing, and CI/CD.\n"
            "Preferred:\n"
            "- Familiarity with AWS or GCP, Kubernetes, PyTorch, FastAPI, and Agile delivery practices."
        ),
        must_have_skills=[
            "Python",
            "SQL",
            "PostgreSQL",
            "REST API",
            "Docker",
            "unit testing",
            "CI/CD",
            "Git",
        ],
        nice_to_have_skills=[
            "AWS",
            "GCP",
            "Kubernetes",
            "PyTorch",
            "FastAPI",
            "pytest",
        ],
        boolean_queries=[
            'Python AND SQL AND ("REST API" OR FastAPI) AND Git',
            '(Docker OR Kubernetes) AND (pytest OR "unit testing") AND "CI/CD"',
            'Python AND (PostgreSQL OR MySQL) AND (AWS OR GCP OR Azure)',
        ],
        knockout_rules={
            "min_experience_months": 6,
            "requires_degree": True,
            "required_languages": ["English"],
            "location_requirement": "Hybrid (London / Berlin)",
        },
    ),
)

_TR_BUILTIN_JDS: tuple[JobPosting, ...] = (
    JobPosting(
        jd_id="tr_junior_ai_ml",
        title="Junior Yapay Zeka / ML Mühendisi",
        lang="tr",
        is_structured=True,
        raw_jd_text=(
            "Junior Yapay Zeka / Makine Öğrenimi Mühendisi\n"
            "Veri bilimi ve ürün geliştirme ekiplerimizle birlikte uçtan uca makine öğrenimi modellerini eğitecek, "
            "FastAPI tabanlı servislerle canlı ortama alacak takım arkadaşı arıyoruz.\n"
            "Sorumluluklar:\n"
            "- PyTorch ve Scikit-learn kullanarak sınıflandırma, tahminleme ve öneri modelleri geliştirmek.\n"
            "- Modelleri Docker konteynerleri ve FastAPI REST API servisleri olarak ölçeklenebilir biçimde sunmak.\n"
            "- pytest ile birim ve entegrasyon testleri yazmak, GitHub Actions CI/CD hatlarını güncel tutmak.\n"
            "- MLflow üzerinden deney takibi ve model versiyonlaması yürütmek.\n"
            "Aranan Nitelikler:\n"
            "- Bilgisayar Mühendisliği, Yazılım Mühendisliği, Bilişim Sistemleri veya ilgili lisans bölümlerinden mezun.\n"
            "- En az 6 ay staj veya junior düzeyinde Python, SQL ve makine öğrenimi deneyimi.\n"
            "- Python, PyTorch, Scikit-learn, SQL, Docker, FastAPI, Git ve birim testi (unit testing) bilgisi.\n"
            "- İyi düzeyde Türkçe ve teknik dokümantasyon okuyabilecek seviyede İngilizce.\n"
            "Tercih Sebebi:\n"
            "- AWS veya GCP bulut deneyimi, Kubernetes, PostgreSQL, MLflow ve CI/CD pratikleri."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "Scikit-learn",
            "SQL",
            "Docker",
            "FastAPI",
            "Git",
            "unit testing",
        ],
        nice_to_have_skills=[
            "AWS",
            "GCP",
            "Kubernetes",
            "MLflow",
            "CI/CD",
            "PostgreSQL",
        ],
        boolean_queries=[
            'Python AND (PyTorch OR TensorFlow) AND SQL AND Git',
            '(FastAPI OR "REST API") AND Docker AND (pytest OR "unit testing" OR "birim testi")',
            '("Makine Öğrenimi" OR "Yapay Zeka" OR "Machine Learning") AND (AWS OR GCP OR Kubernetes OR MLflow)',
        ],
        knockout_rules={
            "min_experience_months": 6,
            "requires_degree": True,
            "required_languages": ["Turkish", "English"],
            "location_requirement": "Hibrit (İstanbul / Ankara)",
        },
    ),
    JobPosting(
        jd_id="tr_nlp_llm",
        title="NLP & LLM Geliştirici",
        lang="tr",
        is_structured=True,
        raw_jd_text=(
            "NLP & LLM Geliştirici\n"
            "Kurumsal bilgi tabanları ve Türkçe/İngilizce müşteri dokümanları üzerinde çalışan yüksek doğruluklu "
            "RAG ve Büyük Dil Modeli (LLM) çözümlerimizi geliştirecek mühendis arıyoruz.\n"
            "Sorumluluklar:\n"
            "- Hugging Face Transformers ve LoRA/PEFT teknikleriyle Türkçe ve çok dilli modelleri ince ayar (fine-tuning) ile uyarlamak.\n"
            "- Vektör veritabanları (Qdrant / pgvector) ile hibrit arama ve RAG mimarileri kurmak.\n"
            "- FastAPI, Docker ve vLLM kullanarak GPU sunucuları üzerinde düşük gecikmeli çıkarım servisleri devreye almak.\n"
            "- Model değerlendirme metriklerini MLflow ve CI/CD boru hatlarına entegre etmek.\n"
            "Aranan Nitelikler:\n"
            "- Üniversitelerin ilgili mühendislik veya bilişim bölümlerinden lisans/yüksek lisans mezunu.\n"
            "- Doğal Dil İşleme (NLP), Transformers, RAG ve LLM sistemlerinde en az 1 yıl (12 ay) profesyonel deneyim.\n"
            "- Python, PyTorch, PostgreSQL, FastAPI ve Docker konularında yetkinlik.\n"
            "Tercih Sebebi:\n"
            "- Kubernetes, AWS, MLflow, vLLM, Qdrant ve otomatik CI/CD süreçleri deneyimi."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "Doğal Dil İşleme",
            "Transformers",
            "RAG",
            "FastAPI",
            "Docker",
            "PostgreSQL",
        ],
        nice_to_have_skills=[
            "Kubernetes",
            "AWS",
            "MLflow",
            "vLLM",
            "Qdrant",
            "CI/CD",
        ],
        boolean_queries=[
            'Python AND PyTorch AND ("Doğal Dil İşleme" OR "Natural Language Processing" OR NLP)',
            '(LLM OR "Büyük Dil Modeli" OR "Large Language Model") AND RAG AND (FastAPI OR Docker)',
            'Transformers AND (LoRA OR PEFT) AND (Kubernetes OR AWS OR MLflow)',
        ],
        knockout_rules={
            "min_experience_months": 12,
            "requires_degree": True,
            "required_languages": ["Turkish", "English"],
            "location_requirement": "Hibrit / Uzaktan (İstanbul)",
        },
    ),
    JobPosting(
        jd_id="tr_computer_vision",
        title="Bilgisayarlı Görü Mühendisi",
        lang="tr",
        is_structured=True,
        raw_jd_text=(
            "Bilgisayarlı Görü Mühendisi\n"
            "Akıllı üretim hatları ve kalite kontrol kameraları için gerçek zamanlı nesne tespiti, segmentasyon ve "
            "hata analizi algoritmaları geliştiren ekibimize katılın.\n"
            "Sorumluluklar:\n"
            "- Endüstriyel kamera akışlarından gelen görüntüler için PyTorch ve OpenCV tabanlı modeller eğitmek.\n"
            "- Eğitilen modelleri ONNX Runtime ve TensorRT ile hızlandırarak Linux sunuculara ve uç cihazlara dağıtmak.\n"
            "- Docker ortamında tekrarlanabilir eğitim/çıkarım paketleri hazırlamak ve pytest ile regresyon testleri kurmak.\n"
            "Aranan Nitelikler:\n"
            "- Bilgisayar, Elektrik-Elektronik veya Mekatronik Mühendisliği mezunu.\n"
            "- Bilgisayarlı Görü alanında en az 1 yıl (12 ay) saha/proje deneyimi.\n"
            "- Python, PyTorch, OpenCV, ONNX Runtime, Linux, Docker ve pytest yetkinliği.\n"
            "Tercih Sebebi:\n"
            "- C++, NVIDIA TensorRT, CUDA, CI/CD, MLflow ve Kubernetes deneyimi."
        ),
        must_have_skills=[
            "Python",
            "PyTorch",
            "OpenCV",
            "Bilgisayarlı Görü",
            "ONNX Runtime",
            "Linux",
            "Docker",
            "pytest",
        ],
        nice_to_have_skills=[
            "C++",
            "TensorRT",
            "CUDA",
            "CI/CD",
            "MLflow",
            "Kubernetes",
        ],
        boolean_queries=[
            'Python AND OpenCV AND (PyTorch OR TensorFlow) AND ("Bilgisayarlı Görü" OR "Computer Vision")',
            '(YOLO OR segmentasyon OR "object detection") AND ("ONNX Runtime" OR TensorRT) AND Linux',
            'Docker AND (pytest OR "unit testing") AND ("CI/CD" OR "C++")',
        ],
        knockout_rules={
            "min_experience_months": 12,
            "requires_degree": True,
            "required_languages": ["Turkish", "English"],
            "location_requirement": "Hibrit (İstanbul / İzmir)",
        },
    ),
    JobPosting(
        jd_id="tr_defense_embedded_ai",
        title="Savunma / Endüstriyel Gömülü AI Mühendisi",
        lang="tr",
        is_structured=True,
        raw_jd_text=(
            "Savunma / Endüstriyel Gömülü Yapay Zeka Mühendisi\n"
            "Ankara Ar-Ge merkezimizde görev almak üzere kaynak kısıtlı gömülü Linux ve NVIDIA Jetson platformlarında "
            "gerçek zamanlı yapay zeka çıkarım yazılımları geliştirecek mühendis arıyoruz.\n"
            "Sorumluluklar:\n"
            "- C++ ve Python ile düşük gecikmeli görüntü işleme ve sensör füzyon modülleri yazmak.\n"
            "- Derin öğrenme modellerini budama (pruning) ve INT8 kuantizasyon yöntemleriyle ONNX Runtime / TensorRT üzerine taşımak.\n"
            "- Hedef donanım üzerinde deterministik bellek yönetimi, Docker tabanlı çapraz derleme ve Git versiyon kontrolü uygulamak.\n"
            "Aranan Nitelikler:\n"
            "- Bilgisayar, Elektrik-Elektronik veya Kontrol Mühendisliği lisans mezunu.\n"
            "- Gömülü sistemler veya Edge AI geliştirme alanında en az 18 ay iş deneyimi.\n"
            "- C++, Python, Linux, OpenCV, ONNX Runtime, TensorRT, Docker ve Git konularında güçlü deneyim.\n"
            "Tercih Sebebi:\n"
            "- CUDA, ROS2, YOLOv8, kuantizasyon (INT8), CI/CD ve birim testi (unit testing) tecrübesi."
        ),
        must_have_skills=[
            "C++",
            "Python",
            "Linux",
            "ONNX Runtime",
            "TensorRT",
            "OpenCV",
            "Docker",
            "Git",
        ],
        nice_to_have_skills=[
            "CUDA",
            "ROS2",
            "YOLOv8",
            "Quantization",
            "CI/CD",
            "unit testing",
        ],
        boolean_queries=[
            '"C++" AND Python AND Linux AND ("Edge AI" OR "gömülü" OR embedded)',
            '(OpenCV OR "Bilgisayarlı Görü" OR "Computer Vision") AND (TensorRT OR "ONNX Runtime")',
            '(kuantizasyon OR Quantization OR pruning) AND (CUDA OR ROS2 OR Docker)',
        ],
        knockout_rules={
            "min_experience_months": 18,
            "requires_degree": True,
            "required_languages": ["Turkish", "English"],
            "location_requirement": "Tam Zamanlı Ofis (Ankara)",
        },
    ),
)

_EN_COMPETING_CVS: tuple[CompetingCV, ...] = (
    CompetingCV(
        cv_id="en_comp_01",
        lang="en",
        tier="strong",
        notes="Strong ML backend/serving engineer with 24 months production experience, Kubernetes, AWS, FastAPI, pytest",
        text=(
            "Maya Patel\n"
            "Machine Learning Engineer — London, UK | maya.patel@example.com | +44 7700 900412\n"
            "SUMMARY\n"
            "Machine Learning Engineer with 2 years of production experience deploying PyTorch models behind "
            "low-latency FastAPI microservices on AWS EKS and Kubernetes.\n"
            "EXPERIENCE\n"
            "Machine Learning Engineer at FinPulse Analytics | 01/2025 – Present\n"
            "- Built FastAPI and Docker inference services for fraud scoring models in PyTorch, cutting p95 latency from 82ms to 29ms.\n"
            "- Deployed autoscaling pods to AWS EKS (Kubernetes) with Redis feature caching and PostgreSQL telemetry.\n"
            "- Automated CI/CD pipelines in GitHub Actions with 92% pytest unit and integration test coverage and MLflow model registry gates.\n"
            "Junior ML Developer at CloudCart AI | 11/2023 – 12/2024\n"
            "- Trained gradient-boosted and neural demand models in scikit-learn and PyTorch, tracked via MLflow.\n"
            "- Exported CPU scoring models to ONNX Runtime for containerized REST API delivery.\n"
            "SKILLS\n"
            "Python, SQL, PostgreSQL, PyTorch, Scikit-learn, FastAPI, REST API, Docker, Kubernetes, AWS, MLflow, Redis, pytest, unit testing, CI/CD, Git, Linux, Prometheus\n"
            "EDUCATION\n"
            "B.S. in Computer Science — University of Manchester | 2020 – 2023 | GPA: 3.8/4.0\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_02",
        lang="en",
        tier="strong",
        notes="Strong NLP & LLM engineer with 30 months experience in RAG, vLLM, LoRA, AWS, MLflow",
        text=(
            "Liam O'Connor\n"
            "NLP & LLM Engineer — Dublin, Ireland | liam.oconnor@example.com | +353 87 555 0192\n"
            "SUMMARY\n"
            "NLP Engineer with 2.5 years of hands-on work fine-tuning Transformers and shipping production RAG pipelines on AWS.\n"
            "EXPERIENCE\n"
            "Applied NLP Engineer at LexiCore AI | 06/2024 – Present\n"
            "- Built hybrid dense+BM25 Retrieval Augmented Generation (RAG) workflows over Qdrant and PostgreSQL pgvector.\n"
            "- Fine-tuned 7B-8B open-weights LLMs with Hugging Face Transformers, LoRA/PEFT, and PyTorch; served via vLLM and Docker on AWS.\n"
            "- Evaluated hallucination and citation recall using Weights & Biases and MLflow automated suites in CI/CD.\n"
            "Junior Data Scientist at CivicText Systems | 05/2023 – 05/2024\n"
            "- Developed named-entity extraction and document classification models in Natural Language Processing using PyTorch and pytest.\n"
            "SKILLS\n"
            "Python, PyTorch, Natural Language Processing, Transformers, Hugging Face, LoRA, PEFT, RAG, Large Language Model, LLM, vLLM, Qdrant, PostgreSQL, SQL, Docker, Kubernetes, AWS, MLflow, Weights & Biases, pytest, Git\n"
            "EDUCATION\n"
            "M.S. in Artificial Intelligence — Trinity College Dublin | 2022 – 2023\n"
            "B.S. in Computer Science — University College Dublin | 2018 – 2022\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_03",
        lang="en",
        tier="strong",
        notes="Strong Computer Vision / Edge AI engineer with 36 months C++, TensorRT, ONNX Runtime, CUDA",
        text=(
            "Kenji Takahashi\n"
            "Computer Vision & Edge AI Engineer — Munich, Germany | kenji.t@example.com | +49 151 2345 6789\n"
            "SUMMARY\n"
            "Perception and embedded AI engineer with 3 years of experience optimizing C++ and PyTorch vision pipelines for NVIDIA Jetson and industrial cameras.\n"
            "EXPERIENCE\n"
            "Computer Vision Engineer at RoboSight GmbH | 01/2024 – Present\n"
            "- Built real-time multi-camera object detection and segmentation pipelines in C++, OpenCV, CUDA, and TensorRT on Jetson Orin.\n"
            "- Applied INT8 quantization and ONNX Runtime compilation, reducing inference latency to 11ms per 1080p frame.\n"
            "- Maintained Docker cross-compilation toolchains, ROS2 perception nodes, and GitHub Actions CI/CD regression tests using pytest.\n"
            "Embedded Vision Developer at OpticFactory | 11/2022 – 12/2023\n"
            "- Trained YOLOv8 and Mask R-CNN defect detectors in PyTorch under Ubuntu Linux.\n"
            "SKILLS\n"
            "Python, C++, PyTorch, OpenCV, Computer Vision, Edge AI, TensorRT, ONNX Runtime, CUDA, DeepStream, ROS2, Quantization, YOLO, Linux, Docker, CI/CD, pytest, Git\n"
            "EDUCATION\n"
            "M.S. in Robotics and Autonomous Systems — Technical University of Munich | 2020 – 2022\n"
            "LANGUAGES\n"
            "English (Fluent), Japanese (Native), German (Intermediate)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_04",
        lang="en",
        tier="strong",
        notes="Strong MLOps & Cloud AI engineer with 24 months Terraform, Kubernetes, AWS/GCP, MLflow",
        text=(
            "Hannah Lindqvist\n"
            "MLOps & Cloud AI Engineer — Stockholm, Sweden | hannah.l@example.com | +46 70 123 4567\n"
            "SUMMARY\n"
            "MLOps engineer specializing in reproducible cloud infrastructure, Kubernetes GPU scheduling, Terraform IaC, and MLflow registries.\n"
            "EXPERIENCE\n"
            "MLOps Engineer at NordicML Platform | 10/2024 – Present\n"
            "- Managed multi-region Kubernetes clusters on AWS EKS and GCP GKE via Terraform and GitHub Actions CI/CD.\n"
            "- Built self-service MLflow tracking, Airflow retraining DAGs, and Prometheus/Grafana alerting for FastAPI model servers.\n"
            "Cloud Platform Engineer at StreamGrid | 09/2023 – 09/2024\n"
            "- Containerized PyTorch training pipelines with Docker, unit testing (pytest), and automated S3/GCS artifact validation.\n"
            "SKILLS\n"
            "Python, Bash, Linux, Docker, Kubernetes, AWS, GCP, Terraform, CI/CD, GitHub Actions, MLflow, FastAPI, Prometheus, Grafana, Airflow, PyTorch, pytest, SQL, Git\n"
            "EDUCATION\n"
            "M.S. in Machine Learning Systems — KTH Royal Institute of Technology | 2021 – 2023\n"
            "LANGUAGES\n"
            "English (Fluent), Swedish (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_05",
        lang="en",
        tier="mid",
        notes="Mid-tier Junior ML backend engineer with 12 months exp, missing Kubernetes/MLflow",
        text=(
            "Daniel Brooks\n"
            "Junior Machine Learning Engineer — Austin, TX | daniel.brooks@example.com | +1 512 555 0144\n"
            "SUMMARY\n"
            "Junior ML Engineer with 1 year of industry experience building Python data pipelines and Flask/FastAPI prediction endpoints.\n"
            "EXPERIENCE\n"
            "Junior ML Engineer at RetailMetrics Inc. | 11/2025 – Present\n"
            "- Built churn prediction models in scikit-learn and PyTorch and wrapped inference in FastAPI and Docker on AWS EC2.\n"
            "- Wrote SQL queries against PostgreSQL and unit tests with pytest for feature preprocessing modules.\n"
            "Data Engineering Intern at LoneStar Data | 05/2025 – 08/2025\n"
            "- Automated daily ETL jobs in Python and Bash on Linux servers.\n"
            "SKILLS\n"
            "Python, SQL, PostgreSQL, PyTorch, Scikit-learn, XGBoost, FastAPI, REST API, Docker, AWS, pytest, Git, Linux\n"
            "EDUCATION\n"
            "B.S. in Data Science — University of Texas at Austin | 2021 – 2025 | GPA: 3.5/4.0\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_06",
        lang="en",
        tier="mid",
        notes="Mid-tier New Grad Applied AI candidate with 8 months research internship and publication",
        text=(
            "Priya Sharma\n"
            "Applied AI Graduate Researcher — Toronto, Canada | priya.sharma@example.com | +1 416 555 0178\n"
            "SUMMARY\n"
            "Recent M.S. graduate in Computer Science focused on transformer retrieval, prompt evaluation, and model compression.\n"
            "EXPERIENCE\n"
            "Applied AI Research Intern at VectorBridge Labs | 04/2026 – Present\n"
            "- Implemented RAG reranking baselines in PyTorch and Hugging Face Transformers, logging ablations in Weights & Biases.\n"
            "- Added pytest evaluation fixtures and reproducible Dockerfiles for internal benchmark runs.\n"
            "PUBLICATIONS\n"
            "- Sharma et al., Efficient Cross-Encoder Distillation for Domain Retrieval, ACL Workshop Paper 2025.\n"
            "SKILLS\n"
            "Python, PyTorch, Transformers, Hugging Face, Natural Language Processing, RAG, Scikit-learn, Weights & Biases, Docker, Linux, Git, pytest\n"
            "EDUCATION\n"
            "M.S. in Computer Science — University of Toronto | 2024 – 2026\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_07",
        lang="en",
        tier="mid",
        notes="Mid-tier Embedded CV developer with 18 months OpenCV/C++/ONNX, lacking TensorRT/Kubernetes/NLP",
        text=(
            "Tomasz Kowalski\n"
            "Computer Vision Developer — Krakow, Poland | tomasz.k@example.com | +48 600 123 456\n"
            "SUMMARY\n"
            "Software developer with 1.5 years of practical experience building OpenCV and YOLO object detection tools in C++ and Python.\n"
            "EXPERIENCE\n"
            "Vision Software Developer at AgroScan Tech | 06/2025 – Present\n"
            "- Integrated industrial USB3 cameras with C++ and OpenCV preprocessing pipelines on Ubuntu Linux.\n"
            "- Trained YOLOv8 models in PyTorch and exported ONNX weights via ONNX Runtime for edge box deployment.\n"
            "Embedded C++ Intern at MicroDrive | 06/2024 – 09/2024\n"
            "- Developed serial telemetry drivers in C++ on ARM Linux.\n"
            "SKILLS\n"
            "Python, C++, OpenCV, PyTorch, YOLO, Computer Vision, ONNX Runtime, Linux, Git, Docker\n"
            "EDUCATION\n"
            "B.Eng. in Automatics and Robotics — AGH University of Krakow | 2020 – 2024\n"
            "LANGUAGES\n"
            "English (Upper-Intermediate), Polish (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_08",
        lang="en",
        tier="mid",
        notes="Mid-tier Graduate Software & AI engineer with strong backend/CI-CD/SQL but light deep learning",
        text=(
            "Sofia Alvarez\n"
            "Graduate Software & ML Engineer — Madrid, Spain | sofia.alvarez@example.com | +34 612 345 678\n"
            "SUMMARY\n"
            "Software engineer with 1 year of backend API development experience and applied scikit-learn modeling.\n"
            "EXPERIENCE\n"
            "Junior Software Engineer at IberiaPay | 10/2025 – Present\n"
            "- Built REST API microservices in Python (FastAPI) and Java backed by PostgreSQL and Docker.\n"
            "- Maintained CI/CD workflows, automated unit testing in pytest, and deployed staging containers to GCP Cloud Run.\n"
            "PROJECTS\n"
            "- Credit Risk Scoring Service: Trained scikit-learn and basic PyTorch classifiers served via REST API.\n"
            "SKILLS\n"
            "Python, Java, SQL, PostgreSQL, FastAPI, REST API, Docker, CI/CD, pytest, unit testing, GCP, Scikit-learn, PyTorch, Git\n"
            "EDUCATION\n"
            "B.S. in Software Engineering — Polytechnic University of Madrid | 2021 – 2025\n"
            "LANGUAGES\n"
            "English (Fluent), Spanish (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_09",
        lang="en",
        tier="weak",
        notes="Weak career-switcher with bootcamp certificates and HTML/JS, no production ML or backend stack",
        text=(
            "Ethan Miller\n"
            "Aspiring AI Developer — Manchester, UK | ethan.miller@example.com | +44 7700 900119\n"
            "SUMMARY\n"
            "Motivated IT support specialist transitioning into Artificial Intelligence after completing an online data bootcamp.\n"
            "EXPERIENCE\n"
            "IT Helpdesk Technician at NorthWest Logistics | 03/2023 – Present\n"
            "- Resolved Windows desktop tickets, printer setups, and Microsoft 365 onboarding.\n"
            "PROJECTS\n"
            "- Portfolio Website: Built a personal blog in HTML, CSS, and JavaScript.\n"
            "- Titanic Survival Notebook: Explored CSV files in Python pandas during a weekend workshop.\n"
            "SKILLS\n"
            "HTML, CSS, JavaScript, Microsoft Excel, Basic Python, pandas, Windows Support, Jira\n"
            "EDUCATION\n"
            "B.A. in Business Administration — Leeds Beckett University | 2019 – 2022\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_10",
        lang="en",
        tier="weak",
        notes="Weak BI/Data Analyst lacking deep learning, Docker, FastAPI, Linux, or cloud infra",
        text=(
            "Claire Dubois\n"
            "Business Intelligence & Data Analyst — Lyon, France | claire.d@example.com | +33 6 12 34 56 78\n"
            "SUMMARY\n"
            "Detail-oriented Data Analyst with 2 years of experience building KPI dashboards in Tableau and Power BI.\n"
            "EXPERIENCE\n"
            "Data Analyst at RetailPlus Europe | 02/2024 – Present\n"
            "- Created weekly executive sales reports using SQL Server, Power BI, and Excel pivot tables.\n"
            "- Cleaned marketing campaign exports with basic pandas scripts.\n"
            "SKILLS\n"
            "SQL, Tableau, Power BI, Microsoft Excel, Google Analytics, Statistics, pandas\n"
            "EDUCATION\n"
            "M.Sc. in Business Analytics — emlyon business school | 2022 – 2023\n"
            "LANGUAGES\n"
            "English (Fluent), French (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_11",
        lang="en",
        tier="weak",
        notes="Weak manual QA tester with no ML, Python backend, or computer vision background",
        text=(
            "Noah Vance\n"
            "Manual QA Tester — Phoenix, AZ | noah.vance@example.com | +1 602 555 0133\n"
            "SUMMARY\n"
            "Quality assurance tester experienced in web regression checklists, bug triage, and release sign-off.\n"
            "EXPERIENCE\n"
            "QA Analyst at ShopWave Systems | 04/2024 – Present\n"
            "- Executed manual UI test plans across Chrome and Safari browsers and logged defects in Jira.\n"
            "- Verified JSON payloads manually using Postman and ran basic Selenium click scripts.\n"
            "SKILLS\n"
            "Manual Testing, Jira, TestRail, Postman, Selenium, Agile Scrum, HTML\n"
            "EDUCATION\n"
            "B.S. in Information Technology — Arizona State University | 2020 – 2024\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_12",
        lang="en",
        tier="keyword_stuffed",
        notes="Keyword-stuffed thin bootcamp CV spamming buzzwords without genuine engineering depth",
        text=(
            "Alex Mercer\n"
            "AI / ML / LLM / MLOps Ninja — Remote | alex.mercer@example.com\n"
            "SUMMARY\n"
            "Passionate Machine Learning Deep Learning Artificial Intelligence NLP LLM RAG Computer Vision MLOps Cloud AI expert.\n"
            "EXPERIENCE\n"
            "AI Bootcamp Fellow at FastTrack Academy | 09/2026 – 12/2026\n"
            "- Completed tutorial notebooks covering Python PyTorch TensorFlow FastAPI Docker Kubernetes AWS GCP MLflow.\n"
            "- Explored ChatGPT prompts and sample datasets.\n"
            "PROJECTS\n"
            "- Demo Classifier: Ran prebuilt Colab script on public dataset.\n"
            "SKILLS AND KEYWORDS\n"
            "Python PyTorch PyTorch TensorFlow Keras Scikit-learn FastAPI Docker Kubernetes Kubernetes AWS GCP Azure "
            "MLflow Weights & Biases CI/CD GitHub Actions Terraform Prometheus Grafana OpenCV TensorRT ONNX Runtime "
            "Transformers Hugging Face LoRA PEFT RAG LLM vLLM Qdrant PostgreSQL SQL C++ Linux pytest unit testing\n"
            "EDUCATION\n"
            "Certificate in Data Science — FastTrack Online Bootcamp | 2026\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_13",
        lang="en",
        tier="keyword_stuffed",
        notes="Keyword-stuffed generic resume repeating buzzword blocks in summary and footer",
        text=(
            "Jordan Blake\n"
            "Machine Learning Specialist — Chicago, IL | jordan.blake@example.com\n"
            "SUMMARY\n"
            "Results-driven Machine Learning Engineer leveraging PyTorch TensorFlow NLP Computer Vision MLOps Docker Kubernetes AWS GCP CI/CD MLflow FastAPI SQL Python to drive synergy.\n"
            "EXPERIENCE\n"
            "Junior Analyst at OmniCorp Services | 05/2025 – 02/2026\n"
            "- Supported internal reporting spreadsheets and attended AI strategy meetings.\n"
            "- Assisted senior staff with Python scripts and SQL queries.\n"
            "CORE COMPETENCIES\n"
            "Machine Learning | Machine Learning | Deep Learning | NLP | Natural Language Processing | Computer Vision | Edge AI | "
            "Python | SQL | PostgreSQL | PyTorch | FastAPI | Docker | Kubernetes | AWS | GCP | CI/CD | MLflow | pytest | ONNX Runtime | TensorRT | C++ | Linux\n"
            "EDUCATION\n"
            "B.S. in Economics — Illinois State University | 2021 – 2025\n"
            "LANGUAGES\n"
            "English (Native)"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_14",
        lang="en",
        tier="broken_layout",
        notes="Two-column PDF extraction interleaving sidebar skills/dates with experience and mid-page footer bleed",
        text=(
            "Elena Rossi    SKILLS & TOOLS\n"
            "ML Engineer    Python, PyTorch, Docker\n"
            "EXPE RIENCE    FastAPI, PostgreSQL, AWS\n"
            "Junior ML Engineer at VisionNet    03/2025 – Present\n"
            "Built inference APIs with    Kubernetes, CI/CD, pytest\n"
            "Elena Rossi – Curriculum Vitae | Page 1 / 2\n"
            "FastAPI and PyTorch models    OpenCV, ONNX Runtime\n"
            "Reduced batch latency by 35%    LANGUAGES\n"
            "EDU CATION    English (Fluent), Italian (Native)\n"
            "M.S. Computer Engineering    Politecnico di Milano    2022 – 2024\n"
            "elena.rossi@example.com    Milan, Italy"
        ),
    ),
    CompetingCV(
        cv_id="en_comp_15",
        lang="en",
        tier="broken_layout",
        notes="Multi-column extraction with ligature corruptions (ﬁ/ﬂ), merged skill columns, and displaced header",
        text=(
            "PROJECTS\n"
            "Multi-Camera Detector    PyTorch    OpenCV    Docker    Linux\n"
            "NLP Document Tagger    Transformers    FastAPI    MLflow    AWS\n"
            "WORK HISTORY\n"
            "Applied AI Developer    AeroData Labs    04/2025 – 10/2026\n"
            "Optimized ﬁltering workﬂow and ﬂexible inference pipelines using C++ and ONNX Runtime.\n"
            "Deployed unit tests via pytest and CI/CD runners on Linux.\n"
            "Marcus Chen    marcus.chen@example.com    +1 415 555 0188\n"
            "B.S. Electrical Engineering    UC Davis    2020 – 2024"
        ),
    ),
)

_TR_COMPETING_CVS: tuple[CompetingCV, ...] = (
    CompetingCV(
        cv_id="tr_comp_01",
        lang="tr",
        tier="strong",
        notes="Güçlü ML/Backend mühendisi; 24 ay üretim deneyimi, PyTorch, FastAPI, Docker, Kubernetes, AWS, MLflow, pytest",
        text=(
            "Zeynep Demir\n"
            "Makine Öğrenimi ve Yapay Zeka Mühendisi — İstanbul | zeynep.demir@example.com | +90 532 111 22 33\n"
            "TEKNİK ÖZET\n"
            "2 yıl üretim deneyimine sahip Makine Öğrenimi Mühendisi. PyTorch modellerini FastAPI, Docker ve Kubernetes "
            "üzerinde yüksek erişilebilirlikli mikroservisler olarak canlıya alma konusunda uzman.\n"
            "MESLEKİ DENEYİM\n"
            "Makine Öğrenimi Mühendisi — PayCore Teknoloji A.Ş. | 01/2025 – Devam Ediyor\n"
            "- Sahtecilik tespiti için PyTorch ve Scikit-learn modelleri geliştirdi; FastAPI ve Docker ile AWS EKS (Kubernetes) kümesine dağıttı.\n"
            "- PostgreSQL özellik tabloları ve MLflow model kayıt sistemi kurdu; GitHub Actions CI/CD hatlarında %90 pytest birim testi kapsamı sağladı.\n"
            "Junior Veri Bilimci — Anadolu Bulut Sistemleri | 11/2023 – 12/2024\n"
            "- Talep tahminleme boru hatlarını Python ve SQL ile geliştirip REST API servislerine bağladı.\n"
            "YETENEKLER\n"
            "Python, SQL, PostgreSQL, PyTorch, Scikit-learn, FastAPI, REST API, Docker, Kubernetes, AWS, MLflow, pytest, unit testing, CI/CD, Git, Linux\n"
            "EĞİTİM BİLGİLERİ\n"
            "Lisans, Bilgisayar Mühendisliği — Orta Doğu Teknik Üniversitesi (ODTÜ) | 2019 – 2023 | GNO: 3.64/4.00\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (İleri Seviye)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_02",
        lang="tr",
        tier="strong",
        notes="Güçlü NLP & LLM geliştirici; 30 ay deneyim, Türkçe/İngilizce LLM fine-tuning, RAG, vLLM, Qdrant, AWS",
        text=(
            "Emre Kaya\n"
            "NLP & LLM Geliştirici — İstanbul / Uzaktan | emre.kaya@example.com | +90 533 444 55 66\n"
            "ÖZET\n"
            "2.5 yıllık Doğal Dil İşleme (NLP) ve Büyük Dil Modeli (LLM) geliştirme tecrübesine sahip yapay zeka mühendisi.\n"
            "İŞ DENEYİMİ\n"
            "Kıdemli Junior NLP Mühendisi — FinTech Zeka A.Ş. | 06/2024 – Devam Ediyor\n"
            "- Türkçe bankacılık belgeleri için Hugging Face Transformers ve LoRA/PEFT yöntemleriyle ince ayar (fine-tuning) gerçekleştirdi.\n"
            "- Qdrant vektör veritabanı ve PostgreSQL tabanlı hibrit RAG mimarisi kurguladı; vLLM ve Docker ile AWS üzerinde sundu.\n"
            "- MLflow ve Weights & Biases kullanarak doğruluk metriklerini ve CI/CD kalite kapılarını otomatikleştirdi.\n"
            "NLP Araştırma Mühendisi — DilTeknoloji Ar-Ge | 06/2023 – 05/2024\n"
            "- PyTorch ve FastAPI kullanarak varlık ismi tanıma ve doküman sınıflandırma API'leri geliştirdi.\n"
            "TEKNİK YETKİNLİKLER\n"
            "Python, PyTorch, Doğal Dil İşleme, Natural Language Processing, Transformers, Hugging Face, LoRA, PEFT, RAG, LLM, Büyük Dil Modeli, vLLM, Qdrant, FastAPI, Docker, Kubernetes, AWS, MLflow, PostgreSQL, pytest\n"
            "EĞİTİM\n"
            "Yüksek Lisans, Yapay Zeka ve Veri Mühendisliği — İstanbul Teknik Üniversitesi (İTÜ) | 2022 – 2024\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Akıcı)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_03",
        lang="tr",
        tier="strong",
        notes="Güçlü Bilgisayarlı Görü ve Gömülü AI mühendisi; 36 ay C++, PyTorch, OpenCV, TensorRT, ONNX Runtime, Jetson",
        text=(
            "Burak Arslan\n"
            "Bilgisayarlı Görü ve Gömülü Yapay Zeka Mühendisi — Ankara | burak.arslan@example.com | +90 505 777 88 99\n"
            "PROFİL\n"
            "Savunma ve endüstriyel görüntü işleme projelerinde 3 yıllık C++, PyTorch ve TensorRT gömülü çıkarım deneyimi.\n"
            "DENEYİM\n"
            "Gömülü Yapay Zeka Mühendisi — AselVision Savunma Sistemleri | 01/2024 – Devam Ediyor\n"
            "- NVIDIA Jetson Orin üzerinde C++, OpenCV, CUDA ve TensorRT kullanarak gerçek zamanlı hedef tespit ve takip yazılımı geliştirdi.\n"
            "- YOLOv8 modellerine INT8 kuantizasyon uygulayarak ONNX Runtime ve TensorRT altında 14 ms gecikme elde etti.\n"
            "- Gömülü Linux ortamında ROS2 düğümleri, Docker çapraz derleme ve pytest/GoogleTest CI/CD test süreçlerini yönetti.\n"
            "Bilgisayarlı Görü Uzman Yardımcısı — FabrikaGöz Otomasyon | 10/2022 – 12/2023\n"
            "- Endüstriyel hat kameraları için PyTorch segmentasyon modelleri ve Docker dağıtım paketleri oluşturdu.\n"
            "YETENEKLER\n"
            "C++, Python, PyTorch, OpenCV, Bilgisayarlı Görü, Computer Vision, Edge AI, TensorRT, ONNX Runtime, CUDA, ROS2, YOLOv8, Kuantizasyon, Linux, Docker, CI/CD, Git, pytest\n"
            "EĞİTİM\n"
            "Lisans, Elektrik-Elektronik Mühendisliği — Bilkent Üniversitesi | 2018 – 2022\n"
            "DİLLER\n"
            "Türkçe (Anadil), İngilizce (İleri)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_04",
        lang="tr",
        tier="strong",
        notes="Güçlü MLOps ve Bulut Yapay Zeka mühendisi; 24 ay Kubernetes, Terraform, AWS/GCP, MLflow, Docker",
        text=(
            "Selin Yılmaz\n"
            "MLOps ve Bulut Yapay Zeka Mühendisi — İstanbul | selin.yilmaz@example.com | +90 542 333 11 22\n"
            "TEKNİK PROFİL\n"
            "Ölçeklenebilir yapay zeka eğitim ve servis altyapıları kuran, Kubernetes, Terraform ve MLflow odaklı MLOps mühendisi.\n"
            "MESLEKİ DENEYİM\n"
            "MLOps Mühendisi — VeriBulut Teknoloji | 09/2024 – Devam Ediyor\n"
            "- AWS ve GCP üzerinde Terraform ile GPU destekli Kubernetes (EKS/GKE) kümeleri kurdu ve yönetti.\n"
            "- FastAPI model sunucuları için CI/CD (GitHub Actions), MLflow deney takibi ve Prometheus/Grafana izleme altyapısı geliştirdi.\n"
            "Platform Mühendisi — DijitalTicaret A.Ş. | 09/2023 – 08/2024\n"
            "- PyTorch eğitim boru hatlarını Docker ve Airflow ile otomatikleştirdi; pytest kalite kontrollerini ekledi.\n"
            "YETENEKLER\n"
            "Python, Bash, Linux, Docker, Kubernetes, AWS, GCP, Terraform, CI/CD, MLflow, FastAPI, Prometheus, Grafana, Airflow, PyTorch, pytest, Git, SQL\n"
            "EĞİTİM BİLGİLERİ\n"
            "Lisans, Bilgisayar Mühendisliği — Boğaziçi Üniversitesi | 2019 – 2023\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (İleri Seviye)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_05",
        lang="tr",
        tier="mid",
        notes="Orta seviye Junior ML mühendisi; 12 ay deneyim, FastAPI/Docker/pytest var, Kubernetes/MLflow yok",
        text=(
            "Mert Öztürk\n"
            "Junior Makine Öğrenimi Mühendisi — İstanbul | mert.ozturk@example.com | +90 535 222 44 11\n"
            "ÖZET\n"
            "1 yıllık yazılım ve makine öğrenimi tecrübesine sahip, Python ile veri modelleme ve API servisleme konularında çalışan mühendis.\n"
            "MESLEKİ DENEYİM\n"
            "Junior ML Mühendisi — KargoAkıl Lojistik | 11/2025 – Devam Ediyor\n"
            "- Teslimat süresi tahmini için Scikit-learn ve PyTorch modelleri eğitti; FastAPI ve Docker ile AWS EC2 üzerinde yayınladı.\n"
            "- PostgreSQL sorguları yazdı ve veri doğrulama fonksiyonları için pytest birim testleri ekledi.\n"
            "Veri Bilimi Stajyeri — BilişimMerkezi | 06/2025 – 09/2025\n"
            "- Python ve SQL ile haftalık müşteri segmentasyon analizleri hazırladı.\n"
            "YETENEKLER\n"
            "Python, SQL, PostgreSQL, PyTorch, Scikit-learn, XGBoost, FastAPI, Docker, AWS, pytest, Git, Linux\n"
            "EĞİTİM BİLGİLERİ\n"
            "Lisans, Matematik Mühendisliği — Yıldız Teknik Üniversitesi | 2021 – 2025 | GNO: 3.31/4.00\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Orta-İleri)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_06",
        lang="tr",
        tier="mid",
        notes="Orta seviye yeni mezun NLP adayı; 8 ay staj, BERT/RAG bilgisi var, Docker/Kubernetes/FastAPI sınırlı",
        text=(
            "Elif Şahin\n"
            "Yeni Mezun NLP & Yapay Zeka Uzmanı — Ankara | elif.sahin@example.com | +90 506 888 77 44\n"
            "ÖZET\n"
            "Doğal Dil İşleme ve Türkçe metin sınıflandırma üzerine odaklanan yeni mezun bilgisayar mühendisi.\n"
            "DENEYİM\n"
            "NLP Stajyeri — Söylem Yapay Zeka | 04/2026 – Devam Ediyor\n"
            "- Hugging Face Transformers ve PyTorch ile Türkçe duygu analizi ve RAG prototipi geliştirdi.\n"
            "- Deney sonuçlarını Weights & Biases üzerinde raporladı, temel SQL veri temizliği yaptı.\n"
            "PROJELER\n"
            "- Bitirme Projesi: Türkçe hukuk metinleri için BERT tabanlı özetleme sistemi.\n"
            "YETENEKLER\n"
            "Python, PyTorch, Doğal Dil İşleme, Transformers, Hugging Face, RAG, SQL, Git, Weights & Biases\n"
            "EĞİTİM\n"
            "Lisans, Bilgisayar Mühendisliği — Hacettepe Üniversitesi | 2022 – 2026 | GNO: 3.45/4.00\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (İyi)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_07",
        lang="tr",
        tier="mid",
        notes="Orta seviye endüstriyel görüntü işleme geliştiricisi; 18 ay OpenCV/C++/YOLOv8/ONNX, bulut/NLP yok",
        text=(
            "Caner Aydın\n"
            "Görüntü İşleme Yazılım Geliştiricisi — İzmir | caner.aydin@example.com | +90 538 999 00 11\n"
            "ÖZET\n"
            "1.5 yıldır üretim bantları için OpenCV, Python ve C++ tabanlı kamera denetim yazılımları geliştiren mühendis.\n"
            "MESLEKİ DENEYİM\n"
            "Görüntü İşleme Geliştiricisi — EgeKalite Otomasyon | 06/2025 – Devam Ediyor\n"
            "- Endüstriyel kamera akışlarından alınan parça görüntülerini OpenCV ve C++ ile işledi.\n"
            "- PyTorch üzerinden YOLOv8 yüzey hatası tespiti modeli eğitip ONNX Runtime ile Linux endüstriyel PC'lere kurdu.\n"
            "YETENEKLER\n"
            "Python, C++, OpenCV, PyTorch, YOLOv8, Bilgisayarlı Görü, ONNX Runtime, Linux, Git, Docker\n"
            "EĞİTİM BİLGİLERİ\n"
            "Lisans, Bilgisayar Mühendisliği — Ege Üniversitesi | 2020 – 2024\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Orta)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_08",
        lang="tr",
        tier="mid",
        notes="Orta seviye Yazılım ve AI mühendisi; güçlü backend/CI-CD/PostgreSQL, derin öğrenme deneyimi başlangıç",
        text=(
            "Deniz Karaca\n"
            "Yazılım ve Yapay Zeka Mühendisi — Ankara | deniz.karaca@example.com | +90 544 666 55 44\n"
            "ÖZET\n"
            "Backend servis geliştirme, veritabanı tasarımı ve makine öğrenimi entegrasyonu alanlarında 1 yıllık deneyim.\n"
            "MESLEKİ DENEYİM\n"
            "Yazılım Geliştirme Mühendisi — KamuTek Yazılım | 10/2025 – Devam Ediyor\n"
            "- Python (FastAPI) ve Java kullanarak PostgreSQL destekli kurumsal REST API servisleri yazdı.\n"
            "- Docker konteynerleri, Jenkins CI/CD süreçleri ve pytest birim testleri ile yazılım kalitesini güvence altına aldı.\n"
            "- Scikit-learn ve temel PyTorch kullanarak belge yönlendirme sınıflandırıcısı prototipi oluşturdu.\n"
            "YETENEKLER\n"
            "Python, Java, SQL, PostgreSQL, FastAPI, REST API, Docker, CI/CD, pytest, unit testing, Scikit-learn, PyTorch, Git\n"
            "EĞİTİM BİLGİLERİ\n"
            "Lisans, Yazılım Mühendisliği — Gazi Üniversitesi | 2021 – 2025\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Orta-İleri)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_09",
        lang="tr",
        tier="weak",
        notes="Zayıf aday; BT destek ve temel web arayüzü geçmişi, üretim ML/PyTorch/Docker deneyimi yok",
        text=(
            "Ahmet Yıldız\n"
            "BT Destek Uzmanı ve Junior Web Geliştirici — Bursa | ahmet.yildiz@example.com | +90 554 101 20 30\n"
            "ÖZET\n"
            "Bilgi teknolojileri destek süreçlerinde çalışan ve çevrimiçi eğitimlerle yapay zeka alanına geçiş yapmak isteyen aday.\n"
            "İŞ DENEYİMİ\n"
            "BT Destek Uzmanı — Marmara Lojistik | 02/2023 – Devam Ediyor\n"
            "- Şirket içi bilgisayar kurulumları, ağ sorun giderme ve kullanıcı destek taleplerini çözdü.\n"
            "PROJELER\n"
            "- Kurumsal Tanıtım Sayfası: HTML, CSS ve JavaScript kullanarak statik web sitesi hazırladı.\n"
            "YETENEKLER\n"
            "HTML, CSS, JavaScript, Windows Yönetimi, Teknik Destek, MS Office, Temel Python\n"
            "EĞİTİM\n"
            "Lisans, İşletme — Uludağ Üniversitesi | 2018 – 2022\n"
            "DİLLER\n"
            "Türkçe (Anadil), İngilizce (Başlangıç)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_10",
        lang="tr",
        tier="weak",
        notes="Zayıf aday; Power BI/Excel odaklı iş zekası analisti, derin öğrenme/FastAPI/Linux yok",
        text=(
            "Merve Çelik\n"
            "İş Zekası ve Raporlama Uzmanı — İstanbul | merve.celik@example.com | +90 531 505 60 70\n"
            "ÖZET\n"
            "2 yıldır perakende sektöründe SQL raporlama ve Power BI gösterge panelleri hazırlayan veri analisti.\n"
            "DENEYİM\n"
            "İş Zekası Analisti — ModaPazar E-Ticaret | 03/2024 – Devam Ediyor\n"
            "- Haftalık satış ve stok KPI raporlarını SQL Server, Power BI ve Excel ile oluşturdu.\n"
            "- Pazarlama kampanya verilerini temel pandas tablolarıyla özetledi.\n"
            "YETENEKLER\n"
            "SQL, Power BI, Tableau, Microsoft Excel, Raporlama, İstatistik, pandas\n"
            "EĞİTİM\n"
            "Lisans, Ekonometri — Marmara Üniversitesi | 2019 – 2023\n"
            "DİLLER\n"
            "Türkçe (Anadil), İngilizce (Orta)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_11",
        lang="tr",
        tier="weak",
        notes="Zayıf aday; manuel yazılım test uzmanı, Python/AI/ML/Docker deneyimi bulunmuyor",
        text=(
            "Hakan Koç\n"
            "Manuel Yazılım Test Uzmanı — İzmir | hakan.koc@example.com | +90 507 303 40 50\n"
            "ÖZET\n"
            "Web ve mobil uygulamalarda manuel test senaryosu hazırlama ve hata takibi konusunda deneyimli QA uzmanı.\n"
            "DENEYİM\n"
            "Test Uzmanı — Akdeniz Yazılım Hizmetleri | 05/2024 – Devam Ediyor\n"
            "- Jira üzerinden hata kayıtları açtı, regresyon test listelerini manuel olarak uyguladı.\n"
            "- Postman aracılığıyla temel API yanıt kodlarını kontrol etti.\n"
            "YETENEKLER\n"
            "Manuel Test, Jira, Postman, Test Senaryosu Tasarımı, Scrum, Temel HTML\n"
            "EĞİTİM\n"
            "Önlisans, Bilgisayar Programcılığı — Dokuz Eylül Üniversitesi | 2021 – 2023\n"
            "DİLLER\n"
            "Türkçe (Anadil), İngilizce (Orta)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_12",
        lang="tr",
        tier="keyword_stuffed",
        notes="Anahtar kelime doldurulmuş özgeçmiş; 2 aylık kurs projesi etrafında yapay terim yığını",
        text=(
            "Kerem Doğan\n"
            "Yapay Zeka / ML / LLM / MLOps Uzmanı — İstanbul | kerem.dogan@example.com\n"
            "ÖZET\n"
            "Yapay Zeka Makine Öğrenimi Derin Öğrenme Doğal Dil İşleme Bilgisayarlı Görü LLM RAG MLOps Bulut AI tutkunu geliştirici.\n"
            "DENEYİM\n"
            "Yapay Zeka Kursiyeri — HızlıKariyer Akademi | 09/2026 – 11/2026\n"
            "- Eğitim videolarında Python PyTorch TensorFlow FastAPI Docker Kubernetes AWS GCP MLflow örneklerini çalıştırdı.\n"
            "YETENEKLER VE ANAHTAR KELİMELER\n"
            "Python PyTorch PyTorch TensorFlow Keras Scikit-learn FastAPI Docker Kubernetes Kubernetes AWS GCP Azure "
            "MLflow Weights & Biases CI/CD GitHub Actions Terraform OpenCV TensorRT ONNX Runtime C++ Linux "
            "Transformers Hugging Face LoRA PEFT RAG LLM vLLM Qdrant PostgreSQL SQL pytest unit testing\n"
            "EĞİTİM\n"
            "Veri Bilimi Sertifika Programı — Çevrimiçi Akademi | 2026\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Orta)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_13",
        lang="tr",
        tier="keyword_stuffed",
        notes="Anahtar kelime tekrarlı zayıf özgeçmiş; ölçülebilir başarı veya derin mühendislik katkısı yok",
        text=(
            "Sude Aksoy\n"
            "Makine Öğrenimi Geliştiricisi — Ankara | sude.aksoy@example.com\n"
            "ÖZET\n"
            "PyTorch TensorFlow Doğal Dil İşleme Bilgisayarlı Görü MLOps Docker Kubernetes AWS GCP CI/CD MLflow FastAPI SQL Python "
            "teknolojileriyle yüksek katma değerli yapay zeka çözümleri sunan aday.\n"
            "DENEYİM\n"
            "Operasyon Asistanı — Merkez Veri Hizmetleri | 04/2025 – 01/2026\n"
            "- Günlük Excel tablolarını güncelledi ve haftalık ekip toplantı notlarını tuttu.\n"
            "TEMEL YETKİNLİKLER\n"
            "Makine Öğrenimi | Makine Öğrenimi | Yapay Zeka | Doğal Dil İşleme | Bilgisayarlı Görü | Edge AI | "
            "Python | SQL | PostgreSQL | PyTorch | FastAPI | Docker | Kubernetes | AWS | GCP | CI/CD | MLflow | pytest | ONNX Runtime | TensorRT | C++ | Linux\n"
            "EĞİTİM\n"
            "Lisans, İktisat — Ankara Üniversitesi | 2020 – 2024\n"
            "DİL BİLGİSİ\n"
            "Türkçe (Anadil), İngilizce (Orta)"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_14",
        lang="tr",
        tier="broken_layout",
        notes="İki sütunlu Türkçe PDF çıkarım kırılması: sütun karışması, bölünmüş başlık ve altbilgi sızıntısı",
        text=(
            "Tolga Şen    YETENEKLER\n"
            "Yapay Zeka Mühendisi    Python, PyTorch, Docker\n"
            "MESLE Kİ DENEYİM    FastAPI, PostgreSQL, AWS\n"
            "Junior AI Mühendisi — AkıllıSistemler    03/2025 – Devam Ediyor\n"
            "Görüntü işleme ve API servisleri    Kubernetes, CI/CD, pytest\n"
            "Tolga Şen – Özgeçmiş | Sayfa 1 / 2\n"
            "geliştirdi, model gecikmesini %30 düşürdü    OpenCV, ONNX Runtime\n"
            "EĞİTİM BİLGİLERİ    DİL BİLGİSİ\n"
            "Bilgisayar Mühendisliği    İstanbul Üni.    Türkçe (Anadil), İngilizce (İyi)\n"
            "tolga.sen@example.com    İstanbul, Türkiye"
        ),
    ),
    CompetingCV(
        cv_id="tr_comp_15",
        lang="tr",
        tier="broken_layout",
        notes="Çok sütunlu PDF çıkarımında yatay sütun birleşimi, ligatür hatası (ﬁ/ﬂ) ve yer değiştirmiş başlık",
        text=(
            "PROJELER\n"
            "Gerçek Zamanlı Nesne Tespiti    PyTorch    OpenCV    Docker    Linux\n"
            "Kurumsal Doküman Asistanı    Transformers    FastAPI    MLflow    AWS\n"
            "İŞ GEÇMİŞİ\n"
            "Yapay Zeka Geliştiricisi    Kariyer Teknoloji    04/2025 – 10/2026\n"
            "Veri ﬁltreleme ve ﬂexible çıkarım boru hatlarını C++ ve ONNX Runtime ile optimize etti.\n"
            "Birim testlerini pytest ve CI/CD süreçleriyle Linux ortamında çalıştırdı.\n"
            "İrem Korkmaz    irem.korkmaz@example.com    +90 539 654 32 10\n"
            "Lisans Yazılım Mühendisliği    İzmir Yüksek Teknoloji Enstitüsü    2020 – 2024"
        ),
    ),
)


def get_builtin_jds(lang: str) -> list[JobPosting]:
    """Return built-in realistic market job postings for the requested language (`en` or `tr`)."""
    resolved = _resolve_lang(lang)
    source = _EN_BUILTIN_JDS if resolved == "en" else _TR_BUILTIN_JDS
    return [_clone_jd(jd) for jd in source]


def get_competing_cvs(lang: str) -> list[CompetingCV]:
    """Return the language-separated competing CV pool (15 EN or 15 TR/bilingual CVs)."""
    resolved = _resolve_lang(lang)
    source = _EN_COMPETING_CVS if resolved == "en" else _TR_COMPETING_CVS
    return [_clone_cv(cv) for cv in source]


def _validate_non_empty_str(value: Any, field_name: str, path: Path) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Custom JD field {field_name!r} must be a non-empty string in {path}")
    return value.strip()


def _validate_str_list(value: Any, field_name: str, path: Path) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"Custom JD field {field_name!r} must be a list of strings in {path}")
    items: list[str] = []
    for idx, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(
                f"Custom JD field {field_name!r}[{idx}] must be a non-empty string in {path}"
            )
        items.append(item.strip())
    return items


def _validate_knockout_rules(value: Any, path: Path) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"Custom JD field 'knockout_rules' must be an object in {path}")
    rules = dict(value)

    if "min_experience_months" in rules and rules["min_experience_months"] is not None:
        months = rules["min_experience_months"]
        if isinstance(months, bool) or not isinstance(months, int) or months < 0:
            raise ValueError(
                f"Custom JD 'knockout_rules.min_experience_months' must be a non-negative integer in {path}"
            )
    if "requires_degree" in rules and rules["requires_degree"] is not None:
        if not isinstance(rules["requires_degree"], bool):
            raise ValueError(
                f"Custom JD 'knockout_rules.requires_degree' must be a boolean in {path}"
            )
    if "required_languages" in rules and rules["required_languages"] is not None:
        rules["required_languages"] = _validate_str_list(
            rules["required_languages"],
            "knockout_rules.required_languages",
            path,
        )
    if "location_requirement" in rules and rules["location_requirement"] is not None:
        rules["location_requirement"] = _validate_non_empty_str(
            rules["location_requirement"],
            "knockout_rules.location_requirement",
            path,
        )
    return rules


def _load_txt_jd(path: Path, resolved_default_lang: str) -> JobPosting:
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
    if not text:
        raise ValueError(f"Custom .txt JD file is empty: {path}")
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), path.stem)
    title = first_line[:120] if first_line else path.stem
    return JobPosting(
        jd_id=f"custom_{path.stem}",
        title=title,
        lang=resolved_default_lang,
        is_structured=False,
        raw_jd_text=text,
        must_have_skills=[],
        nice_to_have_skills=[],
        boolean_queries=[],
        knockout_rules={},
    )


def _load_json_jd(path: Path, resolved_default_lang: str) -> JobPosting:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in custom JD file {path}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError(f"Custom JSON JD root must be an object in {path}")

    missing = [key for key in _REQUIRED_STRUCTURED_JD_KEYS if key not in payload]
    if missing:
        raise ValueError(
            f"Custom JSON JD missing required key(s) {missing} in {path}"
        )

    title = _validate_non_empty_str(payload["title"], "title", path)
    raw_jd_text = _validate_non_empty_str(payload["raw_jd_text"], "raw_jd_text", path).replace(
        "\r\n", "\n"
    )

    jd_id_raw = payload.get("jd_id")
    jd_id = (
        _validate_non_empty_str(jd_id_raw, "jd_id", path)
        if jd_id_raw is not None
        else f"custom_{path.stem}"
    )

    lang_raw = payload.get("lang")
    lang = _resolve_lang(lang_raw) if lang_raw is not None else resolved_default_lang

    must_have_skills = _validate_str_list(payload["must_have_skills"], "must_have_skills", path)
    nice_to_have_skills = (
        _validate_str_list(payload["nice_to_have_skills"], "nice_to_have_skills", path)
        if payload.get("nice_to_have_skills") is not None
        else []
    )
    boolean_queries = (
        _validate_str_list(payload["boolean_queries"], "boolean_queries", path)
        if payload.get("boolean_queries") is not None
        else []
    )
    knockout_rules = (
        _validate_knockout_rules(payload["knockout_rules"], path)
        if payload.get("knockout_rules") is not None
        else {}
    )

    if "is_structured" in payload:
        if not isinstance(payload["is_structured"], bool):
            raise ValueError(f"Custom JD field 'is_structured' must be a boolean in {path}")
        if payload["is_structured"] is False:
            raise ValueError(
                f"Custom JSON JD cannot set 'is_structured' to false in {path}; use .txt for unstructured postings"
            )

    return JobPosting(
        jd_id=jd_id,
        title=title,
        lang=lang,
        is_structured=True,
        raw_jd_text=raw_jd_text,
        must_have_skills=must_have_skills,
        nice_to_have_skills=nice_to_have_skills,
        boolean_queries=boolean_queries,
        knockout_rules=knockout_rules,
    )


def load_custom_jd(jd_path: Path | str, default_lang: str = "en") -> JobPosting:
    """Load a user-supplied `.json` (structured) or `.txt` (unstructured raw text) JD."""
    resolved_default_lang = _resolve_lang(default_lang)
    if not isinstance(jd_path, (Path, str)) or not str(jd_path).strip():
        raise ValueError("Custom JD path must be a non-empty file path")
    path = Path(jd_path)
    if not path.exists():
        raise FileNotFoundError(f"Custom JD file not found: {path}")
    if not path.is_file():
        raise ValueError(f"Custom JD path is not a regular file: {path}")

    suffix = path.suffix.lower()
    if suffix == ".txt":
        return _load_txt_jd(path, resolved_default_lang)
    if suffix == ".json":
        return _load_json_jd(path, resolved_default_lang)
    raise ValueError(
        f"Unsupported custom JD extension {path.suffix!r} for {path}; expected .json or .txt"
    )
