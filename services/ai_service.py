import openai
import os
import logging
from typing import Optional, Dict, List
import json
import time

logger = logging.getLogger(__name__)

class AIService:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv('OPENAI_API_KEY')
        if self.api_key:
            openai.api_key = self.api_key
            logger.info("OpenAI API configured")
        else:
            logger.warning("OpenAI API key not provided")
        
        self.conversation_history = {}
        
    def is_configured(self) -> bool:
        """Check if API key is configured"""
        return bool(self.api_key and self.api_key.startswith('sk-'))
    
    def summarize_text(self, text: str, max_length: int = 500) -> Optional[str]:
        """Summarize text using OpenAI"""
        if not self.is_configured():
            return "❌ OpenAI API key not configured. Please add OPENAI_API_KEY to your .env file."
        
        if not text or len(text.strip()) < 10:
            return "❌ Not enough text to summarize. Please capture more content from the screen."
        
        try:
            prompt = f"""Please provide a concise summary of the following text in about {max_length} characters. Focus on the main points and key information:

{text[:3000]}  # Limit context length

Summary:"""
            
            response = openai.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are a helpful assistant that provides clear, concise summaries of text content."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=300,
                temperature=0.3,
                timeout=30  # Add timeout
            )
            
            summary = response.choices[0].message.content.strip()
            return summary
            
        except openai.APITimeoutError:
            logger.error("OpenAI API timeout")
            return "⏰ Request timed out. Please try again."
        except openai.APIConnectionError:
            logger.error("OpenAI API connection error")
            return "🔌 Connection error. Please check your internet connection."
        except openai.RateLimitError:
            logger.error("OpenAI API rate limit")
            return "🚫 Rate limit exceeded. Please wait a moment and try again."
        except Exception as e:
            logger.error(f"Summarization error: {e}")
            return f"❌ Error generating summary: {str(e)}"
    
    def answer_question(self, text: str, question: str, client_id: str = "default") -> Optional[str]:
        """Answer question based on the provided text"""
        if not self.is_configured():
            return "❌ OpenAI API key not configured. Please add OPENAI_API_KEY to your .env file."
        
        if not text:
            return "❌ No text content available. Please capture screen content first."
        
        # Initialize conversation history for client
        if client_id not in self.conversation_history:
            self.conversation_history[client_id] = []
        
        try:
            # Build conversation context
            messages = [
                {"role": "system", "content": f"""You are a helpful assistant that answers questions based on the provided text content. 
                 Use only the information from the text below. If the answer cannot be found in the text, say so.
                 
                 Text content: {text[:2500]}  # Limit context length"""}
            ]
            
            # Add conversation history (last 3 exchanges)
            history = self.conversation_history[client_id][-6:]  # Last 3 Q&A pairs
            messages.extend(history)
            
            # Add current question
            messages.append({"role": "user", "content": question})
            
            response = openai.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=messages,
                max_tokens=500,
                temperature=0.7,
                timeout=30
            )
            
            answer = response.choices[0].message.content.strip()
            
            # Update conversation history
            self.conversation_history[client_id].extend([
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer}
            ])
            
            # Limit history size
            if len(self.conversation_history[client_id]) > 20:
                self.conversation_history[client_id] = self.conversation_history[client_id][-20:]
            
            return answer
            
        except openai.APITimeoutError:
            logger.error("OpenAI API timeout")
            return "⏰ Request timed out. Please try again."
        except openai.APIConnectionError:
            logger.error("OpenAI API connection error")
            return "🔌 Connection error. Please check your internet connection."
        except openai.RateLimitError:
            logger.error("OpenAI API rate limit")
            return "🚫 Rate limit exceeded. Please wait a moment and try again."
        except Exception as e:
            logger.error(f"Question answering error: {e}")
            return f"❌ Error answering question: {str(e)}"
    
    def analyze_page_content(self, text: str) -> Dict:
        """Analyze page content and provide insights"""
        if not self.is_configured():
            return {"error": "OpenAI API key not configured"}
        
        if not text:
            return {"error": "No text content available"}
        
        try:
            prompt = f"""Analyze the following text content and provide:
1. Main topic/theme (one sentence)
2. Key points (3-5 bullet points)
3. Type of content (article, document, website, etc.)
4. Suggested questions to ask about this content

Text: {text[:2500]}

Please respond in this exact format:
Topic: [topic here]
Key Points: [bullet points here]
Content Type: [type here]
Suggested Questions: [questions here]"""
            
            response = openai.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are a helpful assistant that analyzes text content and provides structured insights."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=600,
                temperature=0.3,
                timeout=30
            )
            
            analysis_text = response.choices[0].message.content.strip()
            
            # Parse the structured response
            try:
                lines = analysis_text.split('\n')
                result = {}
                current_section = None
                
                for line in lines:
                    line = line.strip()
                    if line.startswith('Topic:'):
                        result['topic'] = line.replace('Topic:', '').strip()
                    elif line.startswith('Key Points:'):
                        current_section = 'key_points'
                        result['key_points'] = []
                    elif line.startswith('Content Type:'):
                        result['content_type'] = line.replace('Content Type:', '').strip()
                        current_section = None
                    elif line.startswith('Suggested Questions:'):
                        current_section = 'suggested_questions'
                        result['suggested_questions'] = []
                    elif current_section and line.startswith('-'):
                        result[current_section].append(line[1:].strip())
                    elif current_section and line:
                        result[current_section].append(line)
                
                return result
                
            except:
                # Fallback to text response
                return {"analysis": analysis_text}
                
        except openai.APITimeoutError:
            logger.error("OpenAI API timeout")
            return {"error": "Request timed out. Please try again."}
        except openai.APIConnectionError:
            logger.error("OpenAI API connection error")
            return {"error": "Connection error. Please check your internet connection."}
        except openai.RateLimitError:
            logger.error("OpenAI API rate limit")
            return {"error": "Rate limit exceeded. Please wait a moment and try again."}
        except Exception as e:
            logger.error(f"Content analysis error: {e}")
            return {"error": f"Analysis failed: {str(e)}"}
    
    def clear_conversation_history(self, client_id: str = "default"):
        """Clear conversation history for a client"""
        if client_id in self.conversation_history:
            del self.conversation_history[client_id]
            logger.info(f"Cleared conversation history for client: {client_id}")