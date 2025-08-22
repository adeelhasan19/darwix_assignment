import sqlite3
import numpy as np
from sentence_transformers import SentenceTransformer,util
import nltk
from nltk.corpus import stopwords
import re
import os
from django.conf import settings
import xgboost as xgb
import joblib
from loguru import logger
from groq import Groq

# Download NLTK stopwords (run once)
try:
    logger.info("Checking for NLTK stopwords...")
    nltk.data.find('corpora/stopwords')
except LookupError:
    logger.info("Downloading NLTK stopwords...")
    nltk.download('stopwords')


class BlogSuggestionService:
    def __init__(self):
        logger.info("Initializing BlogSuggestionService...")
        self.model = SentenceTransformer('all-MiniLM-L6-v2')
        self.groq_client =  Groq(base_url="https://api.groq.com/openai/v1",api_key=os.getenv('GROQ_API_KEY'))
        self.stop_words = set(stopwords.words('english'))
        self.corpus_db_path = os.path.join(settings.BASE_DIR, 'blog', 'data', 'titles.db')
        self._ensure_corpus_db()

        # Load or create SERP score model
        self.serp_model_path = os.path.join(settings.BASE_DIR, 'blog', 'models', 'serp_model.xgb')
        self.serp_model = self._load_serp_model()

    def _ensure_corpus_db(self):
        """Create the title corpus database if it doesn't exist"""
        logger.logger.info("Ensuring corpus database exists...")
        os.makedirs(os.path.dirname(self.corpus_db_path), exist_ok=True)
        

    def _load_serp_model(self):
        """Load or create the SERP score prediction model"""
        os.makedirs(os.path.dirname(self.serp_model_path), exist_ok=True)
        
        if os.path.exists(self.serp_model_path):
            return xgb.Booster(model_file=self.serp_model_path)
        else:
            # Create a simple dummy model for demonstration
            # In a real implementation, you'd train this on actual data
            logger.warning("SERP model not found. Creating a dummy model.")
        
    def load_titles(self):
        """Load titles from the SQLite database"""
        logger.info("Loading titles from the database...")
        conn = sqlite3.connect(self.corpus_db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT title, embedding FROM titles")
        titles = []
        embeddings = []
        
        for row in cursor.fetchall():
            titles.append(row[0])
            # Convert blob back to numpy array
            embedding = np.frombuffer(row[1], dtype=np.float32)
            embeddings.append(embedding)
        
        conn.close()
        return titles, np.array(embeddings)
    

    def clean_title(self, title):
        """Ensure title doesn't start with common stop words"""
        words = title.split()
        if words and words[0].lower() in self.stop_words:
            return ' '.join(words[1:])
        return title

    def to_kebab_case(self, text):
        """Convert text to kebab-case with max 8 tokens"""
        text = re.sub(r'[^\w\s-]', '', text)
        tokens = text.lower().split()
        return '-'.join(tokens[:8])

    def generate_suggestions(self, body_markdown, tone='neutral'):
        """Generate blog post suggestions using the pipeline"""
        # Load titles and embeddings
        titles, title_embs = self.load_titles()
        
        # Encode the blog post body
        body_emb = self.model.encode([body_markdown])[0]
        
        # Calculate similarities
        sims = util.cos_sim(body_emb, title_embs)[0]
        top_idx = sims.argsort(descending=True)[:10]
        candidates = [titles[i] for i in top_idx]
        
        # Apply cleaning to candidates
        cleaned_candidates = [self.clean_title(title) for title in candidates]
        
        # LLM prompt
        prompt = f"""Given these candidate titles: {cleaned_candidates}
        and this blog post: {body_markdown[:500]}
        Suggest 3 high-quality titles (under 60 chars), an SEO meta description (~155 chars), a concise kebab-case slug (max 8 tokens), and 5 keywords.
        Style: {tone}.
        Output as JSON with keys: titles, meta_description, slug, keywords.
        """
        
        try:
            response = self.groq_client.ChatCompletion.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=300
            )
            result = response.choices[0].message['content']
            
            # Parse the JSON response
            import json
            # Extract JSON from response (might be wrapped in text)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            if json_match:
                suggestions = json.loads(json_match.group())
            else:
                raise ValueError("No JSON found in response")
            
            # Apply heuristics
            suggestions['titles'] = [self.clean_title(title) for title in suggestions['titles']]
            suggestions['slug'] = self.to_kebab_case(suggestions['slug'])
            
            # # Calculate SERP score
            # serp_score = self._calculate_serp_score(suggestions)
            # suggestions['serp_score'] = serp_score
            
            return suggestions
            
        except Exception as e:
            logger.error(f"Error generating suggestions: {e}")
            # Return fallback suggestions
            return {e}

    # def _calculate_serp_score(self, suggestions):
    #     """Calculate SERP score using XGBoost model"""
    #     # Extract features from suggestions
    #     features = self._extract_features(suggestions)
        
    #     # Predict SERP score
    #     dmatrix = xgb.DMatrix(features.reshape(1, -1))
    #     return float(self.serp_model.predict(dmatrix)[0])

    def _extract_features(self, suggestions):
        """Extract features for SERP score prediction"""
        # Simple feature extraction
        features = []
        
        # Title features
        for title in suggestions['titles']:
            features.append(len(title))
            features.append(len(title.split()))
        
        # Description features
        features.append(len(suggestions['meta_description']))
        features.append(len(suggestions['meta_description'].split()))
        
        # Keyword features
        features.append(len(suggestions['keywords']))
        
        # Pad with zeros if needed
        while len(features) < 10:
            features.append(0)
        
        return np.array(features[:10])  # Keep only first 10 features