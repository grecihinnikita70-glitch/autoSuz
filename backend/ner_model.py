import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import torch
from peft import AutoPeftModelForTokenClassification
from transformers import AutoTokenizer


logger = logging.getLogger(__name__)


@dataclass
class NEREntity:
    start: int
    end: int
    label: str
    value: str
    confidence: float


class InsuranceNER:
    """
    NER-модель для страховых договоров (ruBERT-base + LoRA адаптер).

    Ожидается, что в adapter_dir лежат файлы вроде:
    - adapter_config.json
    - adapter_model.safetensors
    - tokenizer.json / tokenizer_config.json (опционально)
    """

    def __init__(
        self,
        adapter_dir: str,
        base_model_name: str = "DeepPavlov/rubert-base-cased",
        device: Optional[str] = None,
    ) -> None:
        self.adapter_dir = str(adapter_dir)
        self.base_model_name = base_model_name

        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device

        # Токенизатор
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(self.adapter_dir)
        except Exception:
            self.tokenizer = AutoTokenizer.from_pretrained(self.base_model_name)

        # Загружаем модель через AutoPeftModelForTokenClassification
        # Это автоматически восстановит и адаптер, и классификационную голову
        model = AutoPeftModelForTokenClassification.from_pretrained(
            self.adapter_dir,
            num_labels=13,  # число классов (O + B- и I- для 6 сущностей)
        )
        model.eval()
        model.to(self.device)
        self.model = model

        # Попробуем загрузить id2label из конфига адаптера
        try:
            import json
            config_path = Path(self.adapter_dir) / "adapter_config.json"
            if config_path.exists():
                with open(config_path) as f:
                    cfg = json.load(f)
                if "id2label" in cfg:
                    self.id2label = {int(k): v for k, v in cfg["id2label"].items()}
                    print(f"✅ Загружены метки из конфига: {self.id2label}")
        except Exception as e:
            print(f"⚠️ Не удалось загрузить метки: {e}")

        # Принудительно задаём правильные метки (потому что в конфиге LABEL_0...)
        self.id2label = {
            0: "O",
            1: "B-CONTRACT_NUMBER",
            2: "I-CONTRACT_NUMBER",
            3: "B-CONTRACT_DATE",
            4: "I-CONTRACT_DATE",
            5: "B-INN",
            6: "I-INN",
            7: "B-PLEDGE_NUMBER",
            8: "I-PLEDGE_NUMBER",
            9: "B-TOTAL_SUM",
            10: "I-TOTAL_SUM",
            11: "B-PREMIUM",
            12: "I-PREMIUM",
}
        print(f"✅ Метки загружены: {self.id2label}")

    def _decode_spans(
        self,
        text: str,
        offsets: List[List[int]],
        pred_ids: List[int],
        pred_scores: List[float]
    ) -> List[NEREntity]:
        """
        Сбор BIO-спанов из предсказаний по токенам.
        """
        entities: List[NEREntity] = []
        current_label: Optional[str] = None
        current_start: Optional[int] = None
        current_end: Optional[int] = None
        current_scores: List[float] = []

        def flush() -> None:
            nonlocal current_label, current_start, current_end, current_scores
            if current_label and current_start is not None and current_end is not None and current_end > current_start:
                value = text[current_start:current_end].strip()
                if value:
                    conf = float(sum(current_scores) / len(current_scores)) if current_scores else 0.0
                    entities.append(
                        NEREntity(
                            start=current_start,
                            end=current_end,
                            label=current_label,
                            value=value,
                            confidence=conf,
                        )
                    )
            current_label = None
            current_start = None
            current_end = None
            current_scores = []

        for i, ((s, e), pid, score) in enumerate(zip(offsets, pred_ids, pred_scores)):
            # Пропускаем спец-токены с нулевой длиной
            if e <= s:
                continue

            tag = self.id2label.get(int(pid), "O")
            
            # Если O — сбрасываем
            if tag == "O":
                flush()
                continue
            
            # Получаем тип сущности (убираем B- или I-)
            entity_type = tag[2:] if tag.startswith(("B-", "I-")) else tag
            
            # Если это начало новой сущности (B- или предыдущий был другой)
            if tag.startswith("B-") or current_label != entity_type:
                flush()
                current_label = entity_type
                current_start = s
                current_end = e
                current_scores = [score]
            else:
                # Продолжаем текущую сущность (I- или продолжение)
                current_end = e
                current_scores.append(score)
        
        flush()
        
        # Пост-обработка: удаляем слишком короткие сущности (меньше 2 символов), если они не цифры
        filtered = []
        for e in entities:
            if len(e.value) >= 2 or e.value.isdigit():
                filtered.append(e)
        return filtered

    @torch.no_grad()
    def extract_entities(self, text: str) -> List[Dict[str, object]]:
        """Возвращает список сущностей: {start, end, label, value, confidence}"""
        if not text.strip():
            return []

        enc = self.tokenizer(
            text,
            return_offsets_mapping=True,
            return_tensors="pt",
            add_special_tokens=False,
            truncation=True,
            max_length=512,
        )
        offsets = enc.pop("offset_mapping").squeeze(0).tolist()
        enc = {k: v.to(self.device) for k, v in enc.items()}

        out = self.model(**enc)
        logits = out.logits.squeeze(0)  # [seq_len, num_labels]
        probs = torch.softmax(logits, dim=-1)
        pred_scores, pred_ids = torch.max(probs, dim=-1)

        # Отладочный вывод
        print("\n=== ПРЕДСКАЗАНИЯ МОДЕЛИ ===")
        for i, (pid, score) in enumerate(zip(pred_ids.cpu().tolist(), pred_scores.cpu().tolist())):
            tag = self.id2label.get(int(pid), "O")
            if tag != "O":
                print(f"Токен {i}: {tag} (score={score:.3f})")

        entities = self._decode_spans(
            text=text,
            offsets=offsets,
            pred_ids=pred_ids.cpu().tolist(),
            pred_scores=pred_scores.cpu().tolist(),
        )

        return [
            {
                "start": e.start,
                "end": e.end,
                "label": e.label,
                "value": e.value,
                "confidence": e.confidence,
            }
            for e in entities
        ]


def default_adapter_path() -> str:
    """Путь по умолчанию: <корень проекта>/models/lora_rubert"""
    base_dir = Path(__file__).resolve().parent.parent
    return str(base_dir / "models" / "lora_rubert")