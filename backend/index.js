import express from "express";
import { OpenAI } from "openai";
const app=express();
import dotenv from "dotenv";
dotenv.config();
app.use(express.json());
import cors from "cors";
app.use(cors());
const client=new OpenAI({
    baseURL:"https://router.huggingface.co/v1",
    apiKey: process.env.HF_KEY
});


app.post("/chat", async (req, res) => {
  
  const { message } = req.body;
  console.log("body from backend:", message);
  try {
    const completion = await client.chat.completions.create({
      model: "meta-llama/Llama-3.1-8B-Instruct",
      
      messages: [
        { role: "user", content: message }
      ],
    });

    res.json(completion.choices[0].message);
  } catch (err) {
    console.error(err);
    res.status(500).json({ error: err.message });
  }
});

app.listen(3000,()=>{
    console.log("server is running");
})